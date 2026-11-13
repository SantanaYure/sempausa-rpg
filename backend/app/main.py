from __future__ import annotations

import hashlib
import logging
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import PurePath
from typing import Any
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, Depends, FastAPI, File, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from app.auth import CurrentUser, campaign_role, current_user, get_db, get_settings, require_gm
from app.config import Settings
from app.errors import AppError, ProviderQuotaError
from app.ingestion import index_confirmed_document, process_uploaded_document
from app.rag import RagService
from app.schemas import ConfirmSystemRequest, FeedbackRequest, InviteAcceptRequest, SearchRequest
from app.supabase_rest import SupabaseRest

PDF_SIGNATURE = b"%PDF-"
DOC_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
DOCX_SIGNATURE = b"PK\x03\x04"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings
    app.state.supabase = SupabaseRest(settings)
    yield
    await app.state.supabase.close()


app = FastAPI(title="SemPausa RPG API", version="0.1.0", lifespan=lifespan)
logger = logging.getLogger("sempausa.api")
settings_for_cors = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings_for_cors.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(AppError)
async def handle_app_error(_request, error: AppError):
    return JSONResponse(status_code=error.status_code, content={"detail": error.detail})


@app.exception_handler(ProviderQuotaError)
async def handle_quota_error(_request, _error: ProviderQuotaError):
    logger.warning("gemini_quota_exceeded")
    return JSONResponse(
        status_code=429,
        content={"detail": "O limite gratuito do Gemini foi atingido. Aguarde a renovação da quota e tente novamente."},
        headers={"Retry-After": "3600"},
    )


@app.get("/api/health")
async def health(settings: Settings = Depends(get_settings)):
    return {
        "ok": True,
        "supabase_configured": settings.is_supabase_configured,
        "gemini_configured": settings.is_gemini_configured,
        "generation_model": settings.generation_model,
        "embedding_model": settings.embedding_model,
        "embedding_dimensions": settings.embedding_dimensions,
    }


@app.get("/api/campaigns/{campaign_id}/documents")
async def list_documents(
    campaign_id: UUID,
    user: CurrentUser = Depends(current_user),
    db: SupabaseRest = Depends(get_db),
):
    await campaign_role(db, campaign_id, user)
    return await db.table(
        "GET",
        "documents",
        params={
            "select": "id,campaign_id,file_name,file_extension,status,detected_system,detected_edition,detection_confidence,page_count,processing_ms,indexing_ms,warning_message,error_message,created_at,updated_at",
            "campaign_id": f"eq.{campaign_id}",
            "order": "created_at.desc",
        },
    )


@app.post("/api/campaigns/{campaign_id}/documents", status_code=202)
async def upload_document(
    campaign_id: UUID,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: CurrentUser = Depends(current_user),
    db: SupabaseRest = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    await require_gm(db, campaign_id, user)
    if not settings.is_gemini_configured:
        raise AppError(503, "Configure a chave Gemini no backend antes de enviar documentos.")

    consent = await db.table(
        "GET",
        "ai_data_consents",
        params={
            "select": "accepted_at",
            "user_id": f"eq.{user.id}",
            "consent_version": f"eq.{settings.consent_version}",
            "limit": "1",
        },
    )
    if not consent:
        raise AppError(428, "Leia e aceite o aviso sobre o Gemini gratuito antes de enviar arquivos.")

    extension = PurePath(file.filename or "").suffix.lower().lstrip(".")
    if extension not in {"pdf", "doc", "docx"}:
        raise AppError(415, "Envie um arquivo PDF, DOC ou DOCX.")
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise AppError(413, f"O limite por arquivo é {settings.max_upload_mb} MiB.")
    expected_signature = {"pdf": PDF_SIGNATURE, "doc": DOC_SIGNATURE, "docx": DOCX_SIGNATURE}[extension]
    if not data.startswith(expected_signature):
        raise AppError(415, "O conteúdo do arquivo não corresponde à extensão enviada.")

    document_id = uuid4()
    original_path = f"{campaign_id}/{document_id}/original.{extension}"
    file_name = (file.filename or f"livro.{extension}").replace("\\", "/").split("/")[-1][:240]
    content_type = file.content_type or "application/octet-stream"
    if content_type not in {
        "application/pdf",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/octet-stream",
    }:
        content_type = "application/octet-stream"

    await db.table(
        "POST",
        "documents",
        body={
            "id": str(document_id),
            "campaign_id": str(campaign_id),
            "uploaded_by": str(user.id),
            "file_name": file_name,
            "file_extension": extension,
            "original_storage_path": original_path,
            "status": "processing",
        },
        prefer="return=minimal",
    )
    try:
        await db.upload_object(original_path, data, content_type)
    except Exception:
        await db.table("DELETE", "documents", params={"id": f"eq.{document_id}"})
        raise
    finally:
        await file.close()

    background_tasks.add_task(process_uploaded_document, db, settings, document_id)
    return {"id": str(document_id), "status": "processing", "file_name": file_name}


@app.post("/api/documents/{document_id}/confirm-system", status_code=202)
async def confirm_document_system(
    document_id: UUID,
    request: ConfirmSystemRequest,
    background_tasks: BackgroundTasks,
    user: CurrentUser = Depends(current_user),
    db: SupabaseRest = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    rows = await db.table(
        "GET", "documents", params={"select": "id,campaign_id,status", "id": f"eq.{document_id}", "limit": "1"}
    )
    if not rows:
        raise AppError(404, "Documento não encontrado.")
    campaign_id = UUID(rows[0]["campaign_id"])
    await require_gm(db, campaign_id, user)
    if rows[0]["status"] != "awaiting_system_confirmation":
        raise AppError(409, "O documento não está aguardando confirmação do sistema.")

    campaigns = await db.table(
        "GET", "campaigns", params={"select": "system_name,edition", "id": f"eq.{campaign_id}", "limit": "1"}
    )
    if not campaigns:
        raise AppError(404, "Mesa não encontrada.")
    campaign = campaigns[0]
    chosen_system = request.system_name.strip()
    chosen_edition = request.edition.strip()
    if campaign.get("system_name"):
        same_system = campaign["system_name"].casefold() == chosen_system.casefold()
        same_edition = (campaign.get("edition") or "").casefold() == chosen_edition.casefold()
        if not same_system or not same_edition:
            raise AppError(409, "Esta mesa já está vinculada a outro sistema ou edição. Crie outra mesa para evitar misturar regras.")
    else:
        await db.table(
            "PATCH",
            "campaigns",
            params={"id": f"eq.{campaign_id}"},
            body={
                "system_name": chosen_system,
                "edition": chosen_edition,
                "system_confirmed_at": datetime.now(timezone.utc).isoformat(),
            },
            prefer="return=minimal",
        )

    await db.table(
        "PATCH",
        "documents",
        params={"id": f"eq.{document_id}"},
        body={
            "detected_system": chosen_system,
            "detected_edition": chosen_edition,
            "status": "indexing",
            "error_message": None,
        },
        prefer="return=minimal",
    )
    background_tasks.add_task(index_confirmed_document, db, settings, document_id)
    return {"id": str(document_id), "status": "indexing"}


@app.post("/api/documents/{document_id}/retry", status_code=202)
async def retry_document(
    document_id: UUID,
    background_tasks: BackgroundTasks,
    user: CurrentUser = Depends(current_user),
    db: SupabaseRest = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    rows = await db.table(
        "GET", "documents", params={"select": "campaign_id,status", "id": f"eq.{document_id}", "limit": "1"}
    )
    if not rows:
        raise AppError(404, "Documento não encontrado.")
    campaign_id = UUID(rows[0]["campaign_id"])
    await require_gm(db, campaign_id, user)
    if rows[0]["status"] != "failed":
        raise AppError(409, "Somente documentos com falha podem ser reenviados para processamento.")
    await db.table(
        "PATCH", "documents", params={"id": f"eq.{document_id}"},
        body={
            "status": "processing",
            "error_message": None,
            "processing_ms": None,
            "indexing_ms": None,
        },
        prefer="return=minimal",
    )
    background_tasks.add_task(process_uploaded_document, db, settings, document_id)
    return {"id": str(document_id), "status": "processing"}


@app.delete("/api/documents/{document_id}", status_code=204)
async def delete_document(
    document_id: UUID,
    user: CurrentUser = Depends(current_user),
    db: SupabaseRest = Depends(get_db),
):
    rows = await db.table(
        "GET",
        "documents",
        params={
            "select": "campaign_id,original_storage_path,normalized_pdf_path",
            "id": f"eq.{document_id}",
            "limit": "1",
        },
    )
    if not rows:
        raise AppError(404, "Documento não encontrado.")
    row = rows[0]
    await require_gm(db, UUID(row["campaign_id"]), user)
    paths = {row["original_storage_path"]}
    if row.get("normalized_pdf_path"):
        paths.add(row["normalized_pdf_path"])
    await db.delete_objects(list(paths))
    await db.table("DELETE", "documents", params={"id": f"eq.{document_id}"})
    return Response(status_code=204)


@app.get("/api/documents/{document_id}/source-url")
async def source_url(
    document_id: UUID,
    page: int = Query(ge=1),
    user: CurrentUser = Depends(current_user),
    db: SupabaseRest = Depends(get_db),
):
    rows = await db.table(
        "GET",
        "documents",
        params={
            "select": "campaign_id,normalized_pdf_path,page_count",
            "id": f"eq.{document_id}",
            "status": "eq.ready",
            "limit": "1",
        },
    )
    if not rows:
        raise AppError(404, "A fonte ainda não está disponível.")
    row = rows[0]
    await campaign_role(db, UUID(row["campaign_id"]), user)
    if page > int(row.get("page_count") or 0):
        raise AppError(400, "A página solicitada não existe neste arquivo.")
    url = await db.signed_url(row["normalized_pdf_path"])
    return {"url": f"{url}#page={page}", "expires_in": db.settings.signed_url_seconds}


@app.post("/api/campaigns/{campaign_id}/search")
async def search_rules(
    campaign_id: UUID,
    request: SearchRequest,
    user: CurrentUser = Depends(current_user),
    db: SupabaseRest = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    await campaign_role(db, campaign_id, user)
    if not settings.is_gemini_configured:
        raise AppError(503, "Configure a chave Gemini no backend antes de consultar as regras.")
    consent = await db.table(
        "GET",
        "ai_data_consents",
        params={
            "select": "accepted_at",
            "user_id": f"eq.{user.id}",
            "consent_version": f"eq.{settings.consent_version}",
            "limit": "1",
        },
    )
    if not consent:
        raise AppError(428, "Leia e aceite o aviso sobre o Gemini gratuito antes de consultar as regras.")
    try:
        return await RagService(settings).answer(db, campaign_id, user.id, request.question.strip())
    except ValueError as error:
        raise AppError(409, str(error)) from error


@app.post("/api/campaigns/{campaign_id}/invites")
async def create_invite(
    campaign_id: UUID,
    user: CurrentUser = Depends(current_user),
    db: SupabaseRest = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    await require_gm(db, campaign_id, user)
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=settings.invite_ttl_days)
    active_invites = await db.table(
        "GET",
        "campaign_invites",
        params={
            "select": "id",
            "campaign_id": f"eq.{campaign_id}",
            "revoked_at": "is.null",
            "expires_at": f"gt.{now.isoformat()}",
        },
    )
    for active_invite in active_invites:
        await db.table(
            "PATCH",
            "campaign_invites",
            params={"id": f"eq.{active_invite['id']}"},
            body={"revoked_at": now.isoformat()},
            prefer="return=minimal",
        )
    rows = await db.table(
        "POST",
        "campaign_invites",
        body={
            "campaign_id": str(campaign_id),
            "created_by": str(user.id),
            "token_hash": hashlib.sha256(token.encode("utf-8")).hexdigest(),
            "expires_at": expires_at.isoformat(),
        },
        prefer="return=representation",
    )
    return {
        "invite_id": rows[0]["id"],
        "token": token,
        "expires_at": expires_at.isoformat(),
    }


@app.get("/api/campaigns/{campaign_id}/invites/active")
async def active_invite(
    campaign_id: UUID,
    user: CurrentUser = Depends(current_user),
    db: SupabaseRest = Depends(get_db),
):
    await require_gm(db, campaign_id, user)
    now = datetime.now(timezone.utc)
    rows = await db.table(
        "GET",
        "campaign_invites",
        params={
            "select": "id,expires_at",
            "campaign_id": f"eq.{campaign_id}",
            "revoked_at": "is.null",
            "expires_at": f"gt.{now.isoformat()}",
            "order": "created_at.desc",
            "limit": "1",
        },
    )
    if not rows:
        return None
    return {"invite_id": rows[0]["id"], "expires_at": rows[0]["expires_at"]}


@app.delete("/api/campaigns/{campaign_id}/invites/{invite_id}", status_code=204)
async def revoke_invite(
    campaign_id: UUID,
    invite_id: UUID,
    user: CurrentUser = Depends(current_user),
    db: SupabaseRest = Depends(get_db),
):
    await require_gm(db, campaign_id, user)
    rows = await db.table(
        "PATCH",
        "campaign_invites",
        params={"id": f"eq.{invite_id}", "campaign_id": f"eq.{campaign_id}", "revoked_at": "is.null"},
        body={"revoked_at": datetime.now(timezone.utc).isoformat()},
        prefer="return=representation",
    )
    if not rows:
        raise AppError(404, "Convite não encontrado ou já revogado.")
    return Response(status_code=204)


@app.post("/api/invites/accept")
async def accept_invite(
    request: InviteAcceptRequest,
    user: CurrentUser = Depends(current_user),
    db: SupabaseRest = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    token_hash = hashlib.sha256(request.token.encode("utf-8")).hexdigest()
    invites = await db.table(
        "GET",
        "campaign_invites",
        params={
            "select": "id,campaign_id",
            "token_hash": f"eq.{token_hash}",
            "revoked_at": "is.null",
            "expires_at": f"gt.{now.isoformat()}",
            "limit": "1",
        },
    )
    if not invites:
        raise AppError(404, "Este convite expirou ou foi revogado.")
    campaign_id = invites[0]["campaign_id"]
    await db.table(
        "POST",
        "campaign_members",
        params={"on_conflict": "campaign_id,user_id"},
        body={"campaign_id": campaign_id, "user_id": str(user.id), "role": "player"},
        prefer="resolution=ignore-duplicates,return=minimal",
    )
    return {"campaign_id": campaign_id}


@app.post("/api/history/{history_id}/feedback", status_code=204)
async def submit_feedback(
    history_id: UUID,
    request: FeedbackRequest,
    user: CurrentUser = Depends(current_user),
    db: SupabaseRest = Depends(get_db),
):
    history = await db.table(
        "GET",
        "search_history",
        params={"select": "id", "id": f"eq.{history_id}", "user_id": f"eq.{user.id}", "limit": "1"},
    )
    if not history:
        raise AppError(404, "Consulta não encontrada no seu histórico.")
    await db.table(
        "POST",
        "answer_feedback",
        params={"on_conflict": "search_history_id,user_id"},
        body={"search_history_id": str(history_id), "user_id": str(user.id), "helpful": request.helpful},
        prefer="resolution=merge-duplicates,return=minimal",
    )
    return Response(status_code=204)

