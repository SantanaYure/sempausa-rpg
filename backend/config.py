from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Google Gemini API
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_chat_timeout_ms: int = 10000
    gemini_first_token_timeout_seconds: float = 1.5
    gemini_cooldown_seconds: float = 60.0
    embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 768
    embedding_batch_size: int = 15
    embedding_max_workers: int = 1
    embedding_inter_batch_delay: float = 2.0
    embedding_max_attempts: int = 10

    # Groq API (LLM de backup para chat quando Gemini atingir cota/429/503/lentidão)
    groq_api_key: str = ""
    groq_model: str = "qwen/qwen3.8-27b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_timeout_seconds: float = 15.0
    groq_max_chunks: int = 4
    groq_max_chars_per_chunk: int = 1400

    # Banco de dados (PostgreSQL + pgvector principal; fallback SQLite em dev local)
    database_url: str = "postgresql://postgres:postgres@localhost:5432/sempausa_rpg"
    allow_sqlite_fallback: bool = True
    sqlite_db_path: Path = Path(".rag_cache/sempausa_dev.sqlite3")

    # Parâmetros RAG (.specs/02-rag-pipeline.md)
    rag_top_k_vector: int = 20
    rag_top_k_lexical: int = 20
    rag_final_top_k: int = 6
    rag_rrf_k: int = 60
    rag_min_cosine_similarity: float = 0.45

    # Upload / API
    max_file_size_bytes: int = 50 * 1024 * 1024  # 50 MB
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    workspace_ttl_days: int = 30
    workspace_cleanup_interval_hours: int = 24

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
