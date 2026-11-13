from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings
from app.errors import AppError
from app.supabase_rest import SupabaseRest

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    email: str | None


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> SupabaseRest:
    return request.app.state.supabase


async def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: SupabaseRest = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CurrentUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(401, "Entre na sua conta para continuar.")
    if not settings.is_supabase_configured:
        raise AppError(503, "Configure as chaves do Supabase no backend.")
    payload = await db.authenticate(credentials.credentials)
    try:
        user_id = UUID(payload["id"])
    except (KeyError, ValueError) as exc:
        raise AppError(401, "Não foi possível validar sua conta.") from exc
    return CurrentUser(id=user_id, email=payload.get("email"))


async def campaign_role(db: SupabaseRest, campaign_id: UUID, user: CurrentUser) -> str:
    rows = await db.table(
        "GET",
        "campaign_members",
        params={
            "select": "role",
            "campaign_id": f"eq.{campaign_id}",
            "user_id": f"eq.{user.id}",
            "limit": "1",
        },
    )
    if not rows:
        raise AppError(404, "Esta mesa não existe ou sua conta não tem acesso.")
    return rows[0]["role"]


async def require_gm(db: SupabaseRest, campaign_id: UUID, user: CurrentUser) -> None:
    if await campaign_role(db, campaign_id, user) != "gm":
        raise AppError(403, "Somente o mestre pode administrar os livros desta mesa.")

