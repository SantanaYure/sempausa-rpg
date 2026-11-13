from __future__ import annotations

import io
import logging
import shutil
import subprocess
import tempfile
from time import perf_counter
from pathlib import Path
from typing import Any
from uuid import UUID

import pymupdf
from docx import Document as DocxDocument

from app.config import Settings
from app.errors import DocumentProcessingError, ProviderQuotaError
from app.gemini import GeminiService
from app.supabase_rest import SupabaseRest

CHUNK_CHARS = 3200
CHUNK_OVERLAP = 280
logger = logging.getLogger("sempausa.ingestion")


def _extract_pages(pdf_bytes: bytes) -> list[str]:
    try:
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as document:
            if document.is_encrypted:
                raise DocumentProcessingError("Este PDF está protegido por senha e não pode ser processado.")
            if len(document) == 0:
                raise DocumentProcessingError("O PDF não contém páginas.")
            return [page.get_text("text").strip() for page in document]
    except DocumentProcessingError:
        raise
    except Exception as error:
        raise DocumentProcessingError("Não foi possível ler o PDF enviado.") from error


def _has_selectable_text(pages: list[str]) -> bool:
    nonempty_pages = sum(len(text.strip()) >= 12 for text in pages)
    total_chars = sum(len(text) for text in pages)
    return total_chars >= 100 and nonempty_pages > 0


def _split_page(text: str) -> list[str]:
    compact = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    if not compact:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(compact):
        end = min(start + CHUNK_CHARS, len(compact))
        if end < len(compact):
            paragraph_boundary = compact.rfind("\n", start + int(CHUNK_CHARS * 0.6), end)
            space_boundary = compact.rfind(" ", start + int(CHUNK_CHARS * 0.6), end)
            boundary = max(paragraph_boundary, space_boundary)
            if boundary > start:
                end = boundary
        chunk = compact[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(compact):
            break
        start = max(end - CHUNK_OVERLAP, start + 1)
    return chunks


def _chunks_by_page(pages: list[str]) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    for page_number, text in enumerate(pages, start=1):
        for chunk_index, content in enumerate(_split_page(text)):
            chunks.append(
                {
                    "page_number": page_number,
                    "chunk_index": chunk_index,
                    "content": content,
                }
            )
    return chunks


def _normalize_pdf(file_name: str, extension: str, source: bytes) -> bytes:
    if extension == "pdf":
        return source

    if extension == "docx":
        try:
            DocxDocument(io.BytesIO(source))
        except Exception as error:
            raise DocumentProcessingError("O arquivo DOCX está inválido ou corrompido.") from error

    soffice = shutil.which("soffice")
    if not soffice:
        raise DocumentProcessingError(
            "O conversor de Word não está instalado. Inicie o backend pelo Dockerfile do projeto, que inclui LibreOffice."
        )

    extension = "docx" if extension == "docx" else "doc"
    safe_stem = "source"
    with tempfile.TemporaryDirectory(prefix="sempausa-") as temp_dir:
        folder = Path(temp_dir)
        source_path = folder / f"{safe_stem}.{extension}"
        source_path.write_bytes(source)
        result = subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(folder), str(source_path)],
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        pdf_path = folder / f"{safe_stem}.pdf"
        if result.returncode != 0 or not pdf_path.exists():
            raise DocumentProcessingError("Não foi possível converter este arquivo Word para PDF.")
        return pdf_path.read_bytes()


async def process_uploaded_document(
    db: SupabaseRest,
    settings: Settings,
    document_id: UUID,
) -> None:
    started = perf_counter()
    rows = await db.table(
        "GET", "documents", params={"select": "*", "id": f"eq.{document_id}", "limit": "1"}
    )
    if not rows:
        return
    document = rows[0]
    campaign_id = UUID(document["campaign_id"])
    try:
        original = await db.download_object(document["original_storage_path"])
        extension = document["file_extension"]
        normalized = _normalize_pdf(document["file_name"], extension, original)
        pages = _extract_pages(normalized)
        if not _has_selectable_text(pages):
            raise DocumentProcessingError(
                "Este PDF parece escaneado ou não contém texto selecionável. OCR ainda não está disponível no piloto."
            )

        normalized_path = document["original_storage_path"]
        if extension != "pdf":
            normalized_path = f"{campaign_id}/{document_id}/normalized.pdf"
            await db.upload_object(normalized_path, normalized, "application/pdf")

        preview = "\n\n".join(
            f"[Página {page_number}]\n{text}"
            for page_number, text in enumerate(pages[:12], start=1)
            if text
        )
        guess = await GeminiService(settings).detect_system(document["file_name"], preview)
        empty_pages = sum(not text.strip() for text in pages)
        warning = None
        if empty_pages:
            warning = f"{empty_pages} página(s) sem texto extraível não foram indexadas."

        await db.table(
            "PATCH",
            "documents",
            params={"id": f"eq.{document_id}"},
            body={
                "normalized_pdf_path": normalized_path,
                "status": "awaiting_system_confirmation",
                "detected_system": guess["system_name"] or None,
                "detected_edition": guess["edition"] or None,
                "detection_confidence": guess["confidence"],
                "page_count": len(pages),
                "processing_ms": int((perf_counter() - started) * 1000),
                "warning_message": warning,
                "error_message": None,
            },
            prefer="return=minimal",
        )
    except ProviderQuotaError:
        await _mark_failed(
            db,
            document_id,
            "O limite gratuito do Gemini foi atingido. Tente novamente mais tarde.",
            processing_ms=int((perf_counter() - started) * 1000),
        )
    except DocumentProcessingError as error:
        await _mark_failed(
            db,
            document_id,
            str(error),
            processing_ms=int((perf_counter() - started) * 1000),
        )
    except Exception:
        logger.exception("document_processing_failed", extra={"document_id": str(document_id)})
        await _mark_failed(
            db,
            document_id,
            "Não foi possível processar o arquivo. Tente novamente.",
            processing_ms=int((perf_counter() - started) * 1000),
        )


async def index_confirmed_document(
    db: SupabaseRest,
    settings: Settings,
    document_id: UUID,
) -> None:
    started = perf_counter()
    rows = await db.table(
        "GET",
        "documents",
        params={"select": "id,campaign_id,file_name,normalized_pdf_path", "id": f"eq.{document_id}", "limit": "1"},
    )
    if not rows:
        return
    document = rows[0]
    campaign_id = UUID(document["campaign_id"])
    await db.table(
        "PATCH", "documents", params={"id": f"eq.{document_id}"},
        body={"status": "indexing", "error_message": None}, prefer="return=minimal",
    )
    try:
        pdf_bytes = await db.download_object(document["normalized_pdf_path"])
        pages = _extract_pages(pdf_bytes)
        chunks = _chunks_by_page(pages)
        if not chunks:
            raise DocumentProcessingError("Não há texto indexável neste documento.")

        gemini = GeminiService(settings)
        await db.table(
            "DELETE", "document_chunks", params={"document_id": f"eq.{document_id}"}
        )
        batch_size = max(1, min(settings.embedding_batch_size, 48))
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            vectors = await gemini.embed([item["content"] for item in batch], "RETRIEVAL_DOCUMENT")
            rows_to_insert = [
                {
                    "document_id": str(document_id),
                    "campaign_id": str(campaign_id),
                    "page_number": chunk["page_number"],
                    "chunk_index": chunk["chunk_index"],
                    "content": chunk["content"],
                    "embedding": vector,
                }
                for chunk, vector in zip(batch, vectors, strict=True)
            ]
            for insert_start in range(0, len(rows_to_insert), 12):
                await db.table(
                    "POST",
                    "document_chunks",
                    body=rows_to_insert[insert_start : insert_start + 12],
                    prefer="return=minimal",
                )

        await db.table(
            "PATCH", "documents", params={"id": f"eq.{document_id}"},
            body={
                "status": "ready",
                "error_message": None,
                "indexing_ms": int((perf_counter() - started) * 1000),
            },
            prefer="return=minimal",
        )
    except ProviderQuotaError:
        await db.table("DELETE", "document_chunks", params={"document_id": f"eq.{document_id}"})
        await _mark_failed(
            db,
            document_id,
            "O limite gratuito do Gemini foi atingido. Tente reprocessar mais tarde.",
            indexing_ms=int((perf_counter() - started) * 1000),
        )
    except Exception:
        await db.table("DELETE", "document_chunks", params={"document_id": f"eq.{document_id}"})
        logger.exception("document_indexing_failed", extra={"document_id": str(document_id)})
        await _mark_failed(
            db,
            document_id,
            "A indexação falhou. O mestre pode tentar novamente.",
            indexing_ms=int((perf_counter() - started) * 1000),
        )


async def _mark_failed(
    db: SupabaseRest,
    document_id: UUID,
    message: str,
    *,
    processing_ms: int | None = None,
    indexing_ms: int | None = None,
) -> None:
    logger.warning("document_processing_failed", extra={"document_id": str(document_id), "reason": message})
    body: dict[str, Any] = {"status": "failed", "error_message": message}
    if processing_ms is not None:
        body["processing_ms"] = processing_ms
    if indexing_ms is not None:
        body["indexing_ms"] = indexing_ms
    await db.table(
        "PATCH",
        "documents",
        params={"id": f"eq.{document_id}"},
        body=body,
        prefer="return=minimal",
    )

