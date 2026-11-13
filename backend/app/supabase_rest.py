from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from app.config import Settings
from app.errors import AppError


class SupabaseRest:
    """Small async REST adapter. The secret key is used only by this backend."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.base_url = settings.supabase_url.rstrip("/")
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(45, connect=10))

    async def close(self) -> None:
        await self.http.aclose()

    def _service_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.settings.supabase_secret_key,
            "Authorization": f"Bearer {self.settings.supabase_secret_key}",
        }
        if extra:
            headers.update(extra)
        return headers

    async def authenticate(self, access_token: str) -> dict[str, Any]:
        response = await self.http.get(
            f"{self.base_url}/auth/v1/user",
            headers={
                "apikey": self.settings.supabase_publishable_key,
                "Authorization": f"Bearer {access_token}",
            },
        )
        if response.status_code in (401, 403):
            raise AppError(401, "Sua sessão expirou. Entre novamente.")
        if response.is_error:
            raise AppError(503, "Não foi possível validar a sessão no Supabase.")
        return response.json()

    async def table(
        self,
        method: str,
        name: str,
        *,
        params: dict[str, str] | None = None,
        body: Any = None,
        prefer: str | None = None,
    ) -> Any:
        headers = self._service_headers()
        if prefer:
            headers["Prefer"] = prefer
        if body is not None:
            headers["Content-Type"] = "application/json"
        response = await self.http.request(
            method,
            f"{self.base_url}/rest/v1/{name}",
            params=params,
            json=body,
            headers=headers,
        )
        if response.is_error:
            message = "Falha ao acessar o banco de dados."
            try:
                payload = response.json()
                if payload.get("code") == "23505":
                    message = "Este registro já existe."
            except ValueError:
                pass
            raise AppError(502, message)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    async def rpc(self, name: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        response = await self.http.post(
            f"{self.base_url}/rest/v1/rpc/{name}",
            json=body,
            headers=self._service_headers({"Content-Type": "application/json"}),
        )
        if response.is_error:
            raise AppError(502, "A busca nos materiais falhou. Tente novamente.")
        return response.json() if response.content else []

    async def upload_object(self, path: str, data: bytes, content_type: str) -> None:
        encoded_path = quote(path, safe="/")
        response = await self.http.post(
            f"{self.base_url}/storage/v1/object/{self.settings.storage_bucket}/{encoded_path}",
            content=data,
            headers=self._service_headers(
                {"Content-Type": content_type, "x-upsert": "false"}
            ),
        )
        if response.is_error:
            raise AppError(502, "Não foi possível guardar o arquivo no Supabase Storage.")

    async def delete_objects(self, paths: list[str]) -> None:
        if not paths:
            return
        response = await self.http.delete(
            f"{self.base_url}/storage/v1/object/{self.settings.storage_bucket}",
            json={"prefixes": paths},
            headers=self._service_headers({"Content-Type": "application/json"}),
        )
        if response.is_error:
            raise AppError(502, "Não foi possível remover o arquivo do Storage.")

    async def signed_url(self, path: str) -> str:
        encoded_path = quote(path, safe="/")
        response = await self.http.post(
            f"{self.base_url}/storage/v1/object/sign/{self.settings.storage_bucket}/{encoded_path}",
            json={"expiresIn": self.settings.signed_url_seconds},
            headers=self._service_headers({"Content-Type": "application/json"}),
        )
        if response.is_error:
            raise AppError(502, "Não foi possível abrir a fonte neste momento.")
        signed = response.json().get("signedURL", "")
        if signed.startswith("http"):
            return signed
        return f"{self.base_url}/storage/v1{signed}"

    async def download_object(self, path: str) -> bytes:
        signed = await self.signed_url(path)
        response = await self.http.get(signed)
        if response.is_error:
            raise AppError(502, "Não foi possível processar o arquivo armazenado.")
        return response.content

