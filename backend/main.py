from __future__ import annotations

import asyncio
import hashlib
import logging
import tempfile
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Header,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from backend.config import Settings, get_settings
from backend.rag_core import normalize_file_ext
from backend.repository import StorageRepository, create_repository
from backend.schemas import (
    ChatStreamRequest,
    DocumentListResponse,
    DocumentResponse,
    DocumentStatusResponse,
    ErrorDetail,
    ErrorResponse,
    ProcessingStage,
    WorkspaceCreateRequest,
    WorkspaceResponse,
)
from backend.service import RagService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("sempausa.api")


class AppHttpError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    repo = create_repository(settings)
    service = RagService(repo=repo, settings=settings)
    try:
        service._get_gemini_chat_client()
    except Exception:
        pass

    try:
        removed = repo.cleanup_inactive_workspaces(settings.workspace_ttl_days)
        if removed:
            logger.info(
                "Limpeza TTL inicial removeu %d workspace(s) inativo(s) (> %d dias).",
                removed,
                settings.workspace_ttl_days,
            )
    except Exception as exc:
        logger.warning("Falha na limpeza TTL inicial de workspaces: %s", exc)

    interval_seconds = max(3600, settings.workspace_cleanup_interval_hours * 3600)

    async def _periodic_workspace_cleanup() -> None:
        while True:
            await asyncio.sleep(interval_seconds)
            try:
                removed_count = await asyncio.to_thread(
                    repo.cleanup_inactive_workspaces,
                    settings.workspace_ttl_days,
                )
                if removed_count:
                    logger.info(
                        "Limpeza TTL periódica removeu %d workspace(s) inativo(s).",
                        removed_count,
                    )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Falha na limpeza TTL periódica de workspaces: %s", exc)

    cleanup_task = asyncio.create_task(_periodic_workspace_cleanup())

    app.state.settings = settings
    app.state.repo = repo
    app.state.rag_service = service
    logger.info(
        "sempausa-rpg API pronta | storage=%s | model=%s | embedding=%s | groq_backup=%s",
        repo.backend_name,
        settings.gemini_model,
        settings.embedding_model,
        settings.groq_model if service._has_groq_backup() else "disabled",
    )
    try:
        yield
    finally:
        cleanup_task.cancel()
        with suppress(asyncio.CancelledError):
            await cleanup_task


app = FastAPI(
    title="sempausa-rpg API",
    version="1.0.0",
    lifespan=lifespan,
)

_settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AppHttpError)
async def handle_app_http_error(_request: Request, exc: AppHttpError) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorDetail(code=exc.code, message=exc.message, details=exc.details)
    )
    return JSONResponse(status_code=exc.status_code, content=body.model_dump())


def get_repo(request: Request) -> StorageRepository:
    return request.app.state.repo


def get_rag_service(request: Request) -> RagService:
    return request.app.state.rag_service


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def require_workspace_id(
    x_workspace_id: str | None = Header(default=None, alias="X-Workspace-ID"),
    repo: StorageRepository = Depends(get_repo),
) -> UUID:
    if not x_workspace_id:
        raise AppHttpError(
            status.HTTP_400_BAD_REQUEST,
            "INVALID_WORKSPACE_ID",
            "Cabeçalho X-Workspace-ID ausente.",
        )
    try:
        ws_id = UUID(x_workspace_id)
    except ValueError as exc:
        raise AppHttpError(
            status.HTTP_400_BAD_REQUEST,
            "INVALID_WORKSPACE_ID",
            "Cabeçalho X-Workspace-ID inválido (UUID esperado).",
        ) from exc

    if not repo.workspace_exists(ws_id):
        raise AppHttpError(
            status.HTTP_404_NOT_FOUND,
            "WORKSPACE_NOT_FOUND",
            "Workspace não encontrado ou expirado.",
        )
    return ws_id


# ============================================================================
# Endpoints REST & SSE (.specs/03-api-contracts.md)
# ============================================================================


@app.get("/api/v1/health")
def health_check(
    repo: StorageRepository = Depends(get_repo),
    settings: Settings = Depends(get_app_settings),
):
    groq_key = (settings.groq_api_key or "").strip()
    return {
        "status": "ok",
        "storage": repo.backend_name,
        "gemini_model": settings.gemini_model,
        "embedding_model": settings.embedding_model,
        "groq_backup_enabled": bool(groq_key and groq_key != "sua_chave_aqui"),
        "groq_model": settings.groq_model,
    }


@app.post(
    "/api/v1/workspaces",
    response_model=WorkspaceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_workspace(
    payload: WorkspaceCreateRequest | None = None,
    repo: StorageRepository = Depends(get_repo),
) -> WorkspaceResponse:
    name = payload.name if payload else "Minha Mesa"
    return repo.create_workspace(name=name)


@app.post(
    "/api/v1/documents/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    workspace_id: UUID = Depends(require_workspace_id),
    repo: StorageRepository = Depends(get_repo),
    service: RagService = Depends(get_rag_service),
    settings: Settings = Depends(get_app_settings),
) -> DocumentResponse:
    original_name = Path(file.filename or "documento").name
    file_ext = normalize_file_ext(original_name)
    if file_ext is None:
        raise AppHttpError(
            status.HTTP_400_BAD_REQUEST,
            "UNSUPPORTED_FILE_TYPE",
            "Formato de arquivo não suportado. Use PDF, DOCX, HTML, MD ou TXT.",
        )

    hasher = hashlib.sha256()
    total_bytes = 0
    tmp_file = tempfile.NamedTemporaryFile(
        delete=False, suffix=f".{file_ext}", prefix="sempausa_"
    )
    temp_path = Path(tmp_file.name)

    try:
        with tmp_file:
            while True:
                chunk = await file.read(1024 * 256)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > settings.max_file_size_bytes:
                    raise AppHttpError(
                        status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        "FILE_TOO_LARGE",
                        "O arquivo excede o limite máximo de 50 MB.",
                    )
                hasher.update(chunk)
                tmp_file.write(chunk)

        if total_bytes == 0:
            raise AppHttpError(
                status.HTTP_400_BAD_REQUEST,
                "EMPTY_FILE",
                "O arquivo enviado está vazio.",
            )

        file_hash = hasher.hexdigest()
        existing = repo.find_document_by_hash(workspace_id, file_hash)
        if existing is not None:
            raise AppHttpError(
                status.HTTP_409_CONFLICT,
                "DUPLICATE_DOCUMENT",
                "Este arquivo já foi carregado nesta mesa.",
                details={"document_id": str(existing.id)},
            )

        doc = repo.create_document(
            workspace_id=workspace_id,
            file_name=original_name,
            file_ext=file_ext,
            file_size_bytes=total_bytes,
            file_hash=file_hash,
        )
        repo.touch_workspace(workspace_id)
        service.stages.set(doc.id, ProcessingStage.QUEUED)

        background_tasks.add_task(
            service.process_document_job,
            workspace_id,
            doc.id,
            original_name,
            file_ext,
            temp_path,
        )
        return doc
    except Exception:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass
        raise
    finally:
        await file.close()


@app.get(
    "/api/v1/documents/{document_id}/status",
    response_model=DocumentStatusResponse,
)
def get_document_status(
    document_id: UUID,
    workspace_id: UUID = Depends(require_workspace_id),
    repo: StorageRepository = Depends(get_repo),
    service: RagService = Depends(get_rag_service),
) -> DocumentStatusResponse:
    doc = repo.get_document(workspace_id, document_id)
    if doc is None:
        raise AppHttpError(
            status.HTTP_404_NOT_FOUND,
            "DOCUMENT_NOT_FOUND",
            "Documento não encontrado nesta mesa.",
        )

    state = service.stages.get_state(doc.id, doc.status)
    return DocumentStatusResponse(
        id=doc.id,
        file_name=doc.file_name,
        status=doc.status,
        stage=state.stage,
        progress_percent=state.progress_percent,
        stage_detail=state.stage_detail,
        processed_items=state.processed_items,
        total_items=state.total_items,
        last_activity_at=state.last_activity_at,
        page_count=doc.page_count,
        chunk_count=doc.chunk_count,
        error_code=doc.error_code,
        error_message=doc.error_message,
        updated_at=doc.updated_at,
    )


@app.get("/api/v1/documents", response_model=DocumentListResponse)
def list_documents(
    workspace_id: UUID = Depends(require_workspace_id),
    repo: StorageRepository = Depends(get_repo),
) -> DocumentListResponse:
    docs = repo.list_documents(workspace_id)
    return DocumentListResponse(workspace_id=workspace_id, documents=docs)


@app.delete(
    "/api/v1/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_document(
    document_id: UUID,
    workspace_id: UUID = Depends(require_workspace_id),
    repo: StorageRepository = Depends(get_repo),
    service: RagService = Depends(get_rag_service),
) -> Response:
    deleted = repo.delete_document(workspace_id, document_id)
    if not deleted:
        raise AppHttpError(
            status.HTTP_404_NOT_FOUND,
            "DOCUMENT_NOT_FOUND",
            "Documento não encontrado nesta mesa.",
        )
    service.stages.remove(document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/api/v1/chat/stream")
def chat_stream(
    payload: ChatStreamRequest,
    workspace_id: UUID = Depends(require_workspace_id),
    service: RagService = Depends(get_rag_service),
) -> StreamingResponse:
    return StreamingResponse(
        service.stream_chat(
            workspace_id=workspace_id,
            question=payload.question,
            document_ids=payload.document_ids,
        ),
        media_type="text/event-stream; charset=utf-8",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
