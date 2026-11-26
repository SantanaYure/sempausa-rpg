from __future__ import annotations

import json
import logging
import queue
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import numpy as np
import requests

from backend.config import Settings
from backend.rag_core import (
    DocumentParseError,
    REFUSAL_RESPONSE,
    SYSTEM_PROMPT,
    chunk_pages,
    create_gemini_client,
    embed_texts,
    extract_document,
    stream_groq_chat,
    validate_pdf_selectable,
)
from backend.repository import RetrievedChunkRow, StorageRepository
from backend.schemas import (
    DocumentStatus,
    ProcessingStage,
    SSEDonePayload,
    SSEErrorPayload,
    SSESourcesPayload,
    SSETokenPayload,
    SourceCitation,
)

logger = logging.getLogger("sempausa.service")


def format_sse(event: str, payload_json: str) -> str:
    return f"event: {event}\ndata: {payload_json}\n\n"


@dataclass
class StageState:
    stage: ProcessingStage
    progress_percent: int
    stage_detail: str
    processed_items: int | None = None
    total_items: int | None = None
    last_activity_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


_DEFAULT_STAGE_META: dict[ProcessingStage, tuple[int, str]] = {
    ProcessingStage.QUEUED: (5, "Na fila aguardando início do processamento..."),
    ProcessingStage.VALIDATING: (10, "Verificando texto selecionável..."),
    ProcessingStage.EXTRACTING: (30, "Extraindo páginas, colunas e tabelas..."),
    ProcessingStage.CHUNKING: (60, "Organizando seções e regras em trechos..."),
    ProcessingStage.EMBEDDING: (75, "Indexando busca híbrida..."),
    ProcessingStage.COMPLETED: (100, "Pronto para consulta"),
    ProcessingStage.FAILED: (100, "Falha no processamento"),
}


class StageTracker:
    """Mantém o progresso detalhado em memória para feedback visual durante o polling."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stages: dict[UUID, StageState] = {}

    def set(
        self,
        document_id: UUID,
        stage: ProcessingStage,
        *,
        progress_percent: int | None = None,
        stage_detail: str | None = None,
        processed_items: int | None = None,
        total_items: int | None = None,
    ) -> None:
        default_pct, default_detail = _DEFAULT_STAGE_META[stage]
        pct = default_pct if progress_percent is None else max(0, min(100, progress_percent))
        detail = default_detail if stage_detail is None else stage_detail
        state = StageState(
            stage=stage,
            progress_percent=pct,
            stage_detail=detail,
            processed_items=processed_items,
            total_items=total_items,
        )
        with self._lock:
            self._stages[document_id] = state

    def get_state(self, document_id: UUID, status: DocumentStatus) -> StageState:
        with self._lock:
            state = self._stages.get(document_id)
        if state is not None:
            return state
        if status == DocumentStatus.READY:
            fallback = ProcessingStage.COMPLETED
        elif status == DocumentStatus.ERROR:
            fallback = ProcessingStage.FAILED
        elif status == DocumentStatus.PROCESSING:
            fallback = ProcessingStage.EXTRACTING
        else:
            fallback = ProcessingStage.QUEUED
        default_pct, default_detail = _DEFAULT_STAGE_META[fallback]
        return StageState(
            stage=fallback,
            progress_percent=default_pct,
            stage_detail=default_detail,
        )

    def get(self, document_id: UUID, status: DocumentStatus) -> ProcessingStage:
        return self.get_state(document_id, status).stage

    def remove(self, document_id: UUID) -> None:
        with self._lock:
            self._stages.pop(document_id, None)


class _GeminiFallbackTrigger(Exception):
    """Indica que o Gemini falhou/atrasou antes do 1º token e deve acionar o backup Groq."""


class RagService:
    _QUERY_EMB_CACHE_MAX = 128

    def __init__(self, repo: StorageRepository, settings: Settings) -> None:
        self.repo = repo
        self.settings = settings
        self.stages = StageTracker()
        self._client_lock = threading.Lock()
        self._gemini_client = None
        self._gemini_chat_client = None
        self._groq_session = requests.Session()
        self._emb_cache_lock = threading.Lock()
        self._query_emb_cache: OrderedDict[str, np.ndarray] = OrderedDict()
        self._gemini_cooldown_until: float = 0.0

    def _has_groq_backup(self) -> bool:
        key = (self.settings.groq_api_key or "").strip()
        return bool(key and key != "sua_chave_aqui")

    def _get_gemini_client(self):
        with self._client_lock:
            if self._gemini_client is None:
                self._gemini_client = create_gemini_client(self.settings.gemini_api_key)
            return self._gemini_client

    def _get_gemini_chat_client(self):
        with self._client_lock:
            if self._gemini_chat_client is None:
                self._gemini_chat_client = create_gemini_client(
                    self.settings.gemini_api_key,
                    timeout_ms=self.settings.gemini_chat_timeout_ms,
                    retry_attempts=1,
                )
            return self._gemini_chat_client

    def _embed_query_fast(self, question: str) -> np.ndarray | None:
        cache_key = f"{self.settings.embedding_model}:{self.settings.embedding_dim}:{question.strip().lower()}"
        with self._emb_cache_lock:
            cached = self._query_emb_cache.get(cache_key)
            if cached is not None:
                self._query_emb_cache.move_to_end(cache_key)
                return cached

        try:
            client = self._get_gemini_chat_client()
            q_vec = embed_texts(
                client=client,
                model=self.settings.embedding_model,
                texts=[question],
                task_type="RETRIEVAL_QUERY",
                embedding_dim=self.settings.embedding_dim,
                max_attempts=1,
            )[0]
        except Exception as exc:
            logger.warning(
                "Embedding da pergunta indisponível (%s). Usando fallback de busca lexical (BM25/FTS).",
                exc,
            )
            return None

        with self._emb_cache_lock:
            self._query_emb_cache[cache_key] = q_vec
            self._query_emb_cache.move_to_end(cache_key)
            while len(self._query_emb_cache) > self._QUERY_EMB_CACHE_MAX:
                self._query_emb_cache.popitem(last=False)
        return q_vec

    def process_document_job(
        self,
        workspace_id: UUID,
        document_id: UUID,
        file_name: str,
        file_ext: str,
        temp_path: Path,
    ) -> None:
        try:
            self.stages.set(
                document_id,
                ProcessingStage.VALIDATING,
                progress_percent=10,
                stage_detail="Verificando se o arquivo possui texto selecionável...",
            )
            self.repo.update_document_status(document_id, DocumentStatus.PROCESSING)

            page_count: int | None = None
            if file_ext == "pdf":
                page_count = validate_pdf_selectable(temp_path)

            self.stages.set(
                document_id,
                ProcessingStage.EXTRACTING,
                progress_percent=15,
                stage_detail=(
                    f"Iniciando extração de {page_count} páginas (texto, colunas e tabelas)..."
                    if page_count
                    else "Extraindo conteúdo do arquivo..."
                ),
                processed_items=0 if page_count else None,
                total_items=page_count,
            )

            def on_extract_progress(current_page: int, total_pages: int) -> None:
                pct = 15 + int((current_page / max(total_pages, 1)) * 40)
                self.stages.set(
                    document_id,
                    ProcessingStage.EXTRACTING,
                    progress_percent=pct,
                    stage_detail=f"Lendo página {current_page} de {total_pages} (extraindo texto e tabelas)...",
                    processed_items=current_page,
                    total_items=total_pages,
                )

            pages, detected_pages = extract_document(
                temp_path,
                file_ext,
                on_progress=on_extract_progress,
            )
            if page_count is None:
                page_count = detected_pages

            if not pages:
                raise DocumentParseError(
                    "EMPTY_DOCUMENT",
                    "Não foi possível extrair texto legível deste arquivo.",
                )

            self.stages.set(
                document_id,
                ProcessingStage.CHUNKING,
                progress_percent=60,
                stage_detail=f"Organizando {page_count or len(pages)} páginas em trechos pesquisáveis...",
            )
            chunks = chunk_pages(pages, file_name=file_name)
            if not chunks:
                raise DocumentParseError(
                    "EMPTY_DOCUMENT",
                    "O arquivo não gerou trechos indexáveis.",
                )

            self.repo.update_document_status(
                document_id,
                DocumentStatus.PROCESSING,
                page_count=page_count,
                chunk_count=len(chunks),
            )

            total_chunks = len(chunks)
            self.stages.set(
                document_id,
                ProcessingStage.EMBEDDING,
                progress_percent=65,
                stage_detail=f"Preparando indexação semântica de {total_chunks} trechos...",
                processed_items=0,
                total_items=total_chunks,
            )

            def on_embed_progress(
                done_count: int,
                total_count: int,
                batch_idx: int,
                total_batches: int,
            ) -> None:
                pct = 65 + int((done_count / max(total_count, 1)) * 30)
                self.stages.set(
                    document_id,
                    ProcessingStage.EMBEDDING,
                    progress_percent=pct,
                    stage_detail=(
                        f"Indexando busca semântica: {done_count} de {total_count} trechos "
                        f"(lote {batch_idx}/{total_batches})..."
                    ),
                    processed_items=done_count,
                    total_items=total_count,
                )

            def on_rate_limit(
                attempt: int,
                max_attempts: int,
                delay_seconds: float,
                done_count: int,
                total_count: int,
            ) -> None:
                pct = 65 + int((done_count / max(total_count, 1)) * 30)
                wait_secs = max(1, int(round(delay_seconds)))
                self.stages.set(
                    document_id,
                    ProcessingStage.EMBEDDING,
                    progress_percent=pct,
                    stage_detail=(
                        f"Limite temporário da API Gemini atingido. Aguardando {wait_secs}s para retomar "
                        f"(tentativa {attempt}/{max_attempts}, {done_count}/{total_count} trechos)..."
                    ),
                    processed_items=done_count,
                    total_items=total_count,
                )

            client = create_gemini_client(self.settings.gemini_api_key)
            texts_to_embed = [ch.contextualized_text() for ch in chunks]
            embeddings = embed_texts(
                client=client,
                model=self.settings.embedding_model,
                texts=texts_to_embed,
                task_type="RETRIEVAL_DOCUMENT",
                embedding_dim=self.settings.embedding_dim,
                batch_size=self.settings.embedding_batch_size,
                max_workers=self.settings.embedding_max_workers,
                inter_batch_delay=self.settings.embedding_inter_batch_delay,
                max_attempts=self.settings.embedding_max_attempts,
                on_progress=on_embed_progress,
                on_rate_limit=on_rate_limit,
            )

            self.stages.set(
                document_id,
                ProcessingStage.EMBEDDING,
                progress_percent=97,
                stage_detail=f"Gravando {total_chunks} trechos no índice de busca híbrida...",
                processed_items=total_chunks,
                total_items=total_chunks,
            )
            self.repo.replace_document_chunks(
                workspace_id=workspace_id,
                document_id=document_id,
                chunks=chunks,
                embeddings=embeddings,
            )
            self.repo.update_document_status(
                document_id,
                DocumentStatus.READY,
                page_count=page_count,
                chunk_count=len(chunks),
                error_code=None,
                error_message=None,
            )
            self.stages.set(document_id, ProcessingStage.COMPLETED)
            logger.info(
                "Documento %s (%s) indexado com %d chunks.",
                document_id,
                file_name,
                len(chunks),
            )
        except DocumentParseError as exc:
            logger.warning(
                "Falha esperada ao processar documento %s: %s (%s)",
                document_id,
                exc.code,
                exc.message,
            )
            self.repo.update_document_status(
                document_id,
                DocumentStatus.ERROR,
                error_code=exc.code,
                error_message=exc.message,
            )
            self.stages.set(document_id, ProcessingStage.FAILED)
        except Exception as exc:
            logger.exception("Erro inesperado ao processar documento %s", document_id)
            self.repo.update_document_status(
                document_id,
                DocumentStatus.ERROR,
                error_code="PARSE_FAILED",
                error_message=f"Falha ao processar o arquivo: {exc}",
            )
            self.stages.set(document_id, ProcessingStage.FAILED)
        finally:
            # Privacidade (Spec 02): descartar arquivo bruto imediatamente após indexação
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass

    @staticmethod
    def _build_sources(rows: list[RetrievedChunkRow]) -> list[SourceCitation]:
        return [
            SourceCitation(
                chunk_id=row.id,
                document_id=row.document_id,
                file_name=row.file_name,
                section_title=row.section_title,
                page_number=row.page_number,
                excerpt=row.content,
                score=round(row.rrf_score, 6),
                cosine_similarity=round(row.cosine_similarity, 4),
            )
            for row in rows
        ]

    def _stream_gemini_tokens(
        self,
        user_prompt: str,
        first_token_timeout: float | None = None,
    ) -> Iterator[str]:
        from google.genai import types

        client = self._get_gemini_chat_client()
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.1,
            top_p=0.85,
            max_output_tokens=1024,
        )

        if first_token_timeout is None:
            stream = client.models.generate_content_stream(
                model=self.settings.gemini_model,
                contents=user_prompt,
                config=config,
            )
            for part in stream:
                text = getattr(part, "text", None)
                if text:
                    yield text
            return

        # Quando há backup Groq configurado, impõe um teto para o 1º token do Gemini
        # para garantir troca rápida em caso de 429/503 ou lentidão extrema.
        q: queue.Queue[tuple[str, object]] = queue.Queue()
        cancel_event = threading.Event()

        def _producer() -> None:
            try:
                stream = client.models.generate_content_stream(
                    model=self.settings.gemini_model,
                    contents=user_prompt,
                    config=config,
                )
                for part in stream:
                    if cancel_event.is_set():
                        return
                    text = getattr(part, "text", None)
                    if text:
                        q.put(("tok", text))
                q.put(("end", None))
            except Exception as exc:  # noqa: BLE001
                q.put(("err", exc))

        worker = threading.Thread(target=_producer, daemon=True)
        worker.start()

        try:
            kind, payload = q.get(timeout=first_token_timeout)
        except queue.Empty as exc:
            cancel_event.set()
            raise _GeminiFallbackTrigger(
                f"Gemini não respondeu em {first_token_timeout:.1f}s"
            ) from exc

        if kind == "err":
            raise _GeminiFallbackTrigger(str(payload)) from (
                payload if isinstance(payload, BaseException) else None
            )
        if kind == "end":
            return
        if kind == "tok" and isinstance(payload, str):
            yield payload

        while True:
            kind, payload = q.get()
            if kind == "tok" and isinstance(payload, str):
                yield payload
            elif kind == "err":
                raise payload if isinstance(payload, BaseException) else RuntimeError(str(payload))
            elif kind == "end":
                return

    @staticmethod
    def _build_user_prompt(
        rows: list[RetrievedChunkRow],
        question: str,
        *,
        max_chunks: int | None = None,
        max_chars_per_chunk: int | None = None,
    ) -> str:
        selected = rows[:max_chunks] if max_chunks else rows
        excerpts_blocks: list[str] = []
        for idx, row in enumerate(selected, start=1):
            content = row.content
            if max_chars_per_chunk and len(content) > max_chars_per_chunk:
                content = content[:max_chars_per_chunk].rstrip() + "..."
            excerpts_blocks.append(
                f"[TRECHO {idx} | Arquivo: {row.file_name} | Seção: {row.section_title} | "
                f"Página: {row.page_number}]\n{content}"
            )
        return (
            "<TRECHOS_DO_LIVRO>\n"
            + "\n\n".join(excerpts_blocks)
            + "\n</TRECHOS_DO_LIVRO>\n\n"
            f"<PERGUNTA_DA_MESA>\n{question}\n</PERGUNTA_DA_MESA>\n\n"
            "Responda seguindo estritamente o formato obrigatório e utilizando apenas os trechos acima."
        )

    def _stream_groq_tokens(self, user_prompt: str) -> Iterator[str]:
        return stream_groq_chat(
            api_key=self.settings.groq_api_key,
            model=self.settings.groq_model,
            base_url=self.settings.groq_base_url,
            system_prompt=SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.1,
            top_p=0.85,
            max_tokens=600,
            timeout_seconds=self.settings.groq_timeout_seconds,
            session=self._groq_session,
        )

    def stream_chat(
        self,
        workspace_id: UUID,
        question: str,
        document_ids: list[UUID] | None,
    ) -> Iterator[str]:
        t0 = time.perf_counter()
        self.repo.touch_workspace(workspace_id)
        model_used = self.settings.gemini_model

        try:
            q_vec = self._embed_query_fast(question)

            retrieved = self.repo.hybrid_search(
                workspace_id=workspace_id,
                query_embedding=q_vec,
                query_text=question,
                document_ids=document_ids,
                rrf_k=self.settings.rag_rrf_k,
                candidate_limit=max(
                    self.settings.rag_top_k_vector, self.settings.rag_top_k_lexical
                ),
                final_limit=self.settings.rag_final_top_k,
            )

            # Gate de confiança mínimo (Spec 02 — 4.3)
            filtered = [
                r
                for r in retrieved
                if r.cosine_similarity >= self.settings.rag_min_cosine_similarity
                or r.lexical_score > 0.0
            ]

            if not filtered:
                ttft_ms = int((time.perf_counter() - t0) * 1000)
                yield format_sse(
                    "token",
                    SSETokenPayload(text=REFUSAL_RESPONSE).model_dump_json(),
                )
                yield format_sse(
                    "sources",
                    SSESourcesPayload(grounded=False, sources=[]).model_dump_json(),
                )
                total_ms = int((time.perf_counter() - t0) * 1000)
                yield format_sse(
                    "done",
                    SSEDonePayload(
                        latency_ms=total_ms,
                        ttft_ms=ttft_ms,
                        model=model_used,
                    ).model_dump_json(),
                )
                return

            user_prompt = self._build_user_prompt(filtered, question)
            groq_prompt = self._build_user_prompt(
                filtered,
                question,
                max_chunks=self.settings.groq_max_chunks,
                max_chars_per_chunk=self.settings.groq_max_chars_per_chunk,
            )

            ttft_ms: int | None = None
            full_text_parts: list[str] = []
            has_groq = self._has_groq_backup()
            in_cooldown = has_groq and time.monotonic() < self._gemini_cooldown_until

            if in_cooldown:
                model_used = f"groq:{self.settings.groq_model}"
                for text in self._stream_groq_tokens(groq_prompt):
                    if ttft_ms is None:
                        ttft_ms = int((time.perf_counter() - t0) * 1000)
                    full_text_parts.append(text)
                    yield format_sse(
                        "token", SSETokenPayload(text=text).model_dump_json()
                    )
            else:
                try:
                    gemini_deadline = (
                        self.settings.gemini_first_token_timeout_seconds
                        if has_groq
                        else None
                    )
                    for text in self._stream_gemini_tokens(
                        user_prompt, first_token_timeout=gemini_deadline
                    ):
                        if ttft_ms is None:
                            ttft_ms = int((time.perf_counter() - t0) * 1000)
                        full_text_parts.append(text)
                        yield format_sse(
                            "token", SSETokenPayload(text=text).model_dump_json()
                        )
                except Exception as primary_exc:
                    # Só aciona fallback se ainda não enviou nenhum token ao cliente
                    if full_text_parts or not has_groq:
                        raise
                    self._gemini_cooldown_until = (
                        time.monotonic() + self.settings.gemini_cooldown_seconds
                    )
                    logger.warning(
                        "Gemini indisponível/lento (%s). Acionando backup Groq (%s) com cooldown de %.0fs.",
                        primary_exc,
                        self.settings.groq_model,
                        self.settings.gemini_cooldown_seconds,
                    )
                    model_used = f"groq:{self.settings.groq_model}"
                    for text in self._stream_groq_tokens(groq_prompt):
                        if ttft_ms is None:
                            ttft_ms = int((time.perf_counter() - t0) * 1000)
                        full_text_parts.append(text)
                        yield format_sse(
                            "token", SSETokenPayload(text=text).model_dump_json()
                        )

            full_answer = "".join(full_text_parts)
            is_refusal = (
                "não encontrei essa regra nos documentos carregados"
                in full_answer.lower()
            )
            sources_payload = SSESourcesPayload(
                grounded=not is_refusal,
                sources=[] if is_refusal else self._build_sources(filtered),
            )
            yield format_sse("sources", sources_payload.model_dump_json())

            total_ms = int((time.perf_counter() - t0) * 1000)
            yield format_sse(
                "done",
                SSEDonePayload(
                    latency_ms=total_ms,
                    ttft_ms=ttft_ms or total_ms,
                    model=model_used,
                ).model_dump_json(),
            )
        except DocumentParseError as exc:
            yield format_sse(
                "error",
                SSEErrorPayload(code=exc.code, message=exc.message).model_dump_json(),
            )
            total_ms = int((time.perf_counter() - t0) * 1000)
            yield format_sse(
                "done",
                SSEDonePayload(
                    latency_ms=total_ms,
                    ttft_ms=total_ms,
                    model=model_used,
                ).model_dump_json(),
            )
        except Exception as exc:
            logger.exception("Erro durante streaming SSE")
            yield format_sse(
                "error",
                SSEErrorPayload(
                    code="LLM_STREAM_ERROR",
                    message=f"Falha ao gerar resposta: {exc}",
                ).model_dump_json(),
            )
            # Garante JSON válido mesmo se o cliente aguardar encerramento
            yield format_sse(
                "done",
                json.dumps(
                    {
                        "latency_ms": int((time.perf_counter() - t0) * 1000),
                        "ttft_ms": int((time.perf_counter() - t0) * 1000),
                        "model": model_used,
                    }
                ),
            )
