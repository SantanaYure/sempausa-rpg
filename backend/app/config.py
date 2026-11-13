from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_secret_key: str = ""
    gemini_api_key: str = ""
    generation_model: str = "gemini-3.5-flash-lite"
    embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = 1536
    embedding_batch_size: int = 24
    max_upload_mb: int = 50
    signed_url_seconds: int = 300
    invite_ttl_days: int = 7
    consent_version: str = "gemini-free-2026-11"
    frontend_origins: str = "http://localhost:5173"
    storage_bucket: str = "rpg-rulebooks"
    system_detection_chars: int = 18_000
    chunks_per_search: int = 8

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.frontend_origins.split(",") if origin.strip()]

    @property
    def is_supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_publishable_key and self.supabase_secret_key)

    @property
    def is_gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()

