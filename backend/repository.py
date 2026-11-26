from __future__ import annotations

import logging
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol, Sequence
from uuid import UUID, uuid4

import numpy as np

from backend.config import Settings
from backend.rag_core import BM25Index, ExtractedChunk
from backend.schemas import DocumentResponse, DocumentStatus, WorkspaceResponse

logger = logging.getLogger("sempausa.repository")


@dataclass
class RetrievedChunkRow:
    id: UUID
    document_id: UUID
    file_name: str
    page_number: int
    section_title: str
    chunk_index: int
    has_table: bool
    content: str
    cosine_similarity: float
    lexical_score: float
    vec_rank: int | None
    lex_rank: int | None
    rrf_score: float


class StorageRepository(Protocol):
    backend_name: str

    def create_workspace(self, name: str) -> WorkspaceResponse: ...
    def workspace_exists(self, workspace_id: UUID) -> bool: ...
    def touch_workspace(self, workspace_id: UUID) -> None: ...
    def cleanup_inactive_workspaces(self, max_age_days: int = 30) -> int: ...
    def find_document_by_hash(
        self, workspace_id: UUID, file_hash: str
    ) -> DocumentResponse | None: ...
    def create_document(
        self,
        workspace_id: UUID,
        file_name: str,
        file_ext: str,
        file_size_bytes: int,
        file_hash: str,
    ) -> DocumentResponse: ...
    def get_document(
        self, workspace_id: UUID, document_id: UUID
    ) -> DocumentResponse | None: ...
    def list_documents(self, workspace_id: UUID) -> list[DocumentResponse]: ...
    def update_document_status(
        self,
        document_id: UUID,
        status: DocumentStatus,
        page_count: int | None = None,
        chunk_count: int | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None: ...
    def replace_document_chunks(
        self,
        workspace_id: UUID,
        document_id: UUID,
        chunks: Sequence[ExtractedChunk],
        embeddings: np.ndarray,
    ) -> None: ...
    def delete_document(self, workspace_id: UUID, document_id: UUID) -> bool: ...
    def hybrid_search(
        self,
        workspace_id: UUID,
        query_embedding: np.ndarray | None,
        query_text: str,
        document_ids: list[UUID] | None,
        rrf_k: int,
        candidate_limit: int,
        final_limit: int,
    ) -> list[RetrievedChunkRow]: ...


# ============================================================================
# 1. PostgreSQL + pgvector + FTS (Implementação principal — Spec 01)
# ============================================================================

HYBRID_RRF_SQL = """
WITH ready_chunks AS (
    SELECT
        c.id,
        c.document_id,
        c.file_name,
        c.page_number,
        c.section_title,
        c.chunk_index,
        c.has_table,
        c.content,
        c.embedding,
        c.tsv
    FROM chunks c
    INNER JOIN documents d ON d.id = c.document_id
    WHERE c.workspace_id = %s
      AND d.status = 'ready'
      AND (%s::uuid[] IS NULL OR c.document_id = ANY(%s::uuid[]))
),
vector_search AS (
    SELECT
        rc.id,
        (1.0 - (rc.embedding <=> %s::vector))::DOUBLE PRECISION AS cosine_similarity,
        ROW_NUMBER() OVER (ORDER BY rc.embedding <=> %s::vector ASC) AS vec_rank
    FROM ready_chunks rc
    ORDER BY rc.embedding <=> %s::vector ASC
    LIMIT %s
),
ts_queries AS (
    SELECT
        websearch_to_tsquery('portuguese', %s) AS q_pt,
        websearch_to_tsquery('simple',     %s) AS q_simple
),
lexical_search AS (
    SELECT
        rc.id,
        GREATEST(
            ts_rank_cd(rc.tsv, tq.q_pt, 32),
            ts_rank_cd(rc.tsv, tq.q_simple, 32)
        )::DOUBLE PRECISION AS lexical_score,
        ROW_NUMBER() OVER (
            ORDER BY GREATEST(
                ts_rank_cd(rc.tsv, tq.q_pt, 32),
                ts_rank_cd(rc.tsv, tq.q_simple, 32)
            ) DESC
        ) AS lex_rank
    FROM ready_chunks rc
    CROSS JOIN ts_queries tq
    WHERE rc.tsv @@ tq.q_pt OR rc.tsv @@ tq.q_simple
    ORDER BY lexical_score DESC
    LIMIT %s
),
rrf_combined AS (
    SELECT
        COALESCE(v.id, l.id) AS chunk_id,
        COALESCE(v.cosine_similarity, 0.0) AS cosine_similarity,
        COALESCE(l.lexical_score, 0.0) AS lexical_score,
        v.vec_rank,
        l.lex_rank,
        (
            COALESCE(1.0 / (%s + v.vec_rank), 0.0) +
            COALESCE(1.0 / (%s + l.lex_rank), 0.0)
        )::DOUBLE PRECISION AS rrf_score
    FROM vector_search v
    FULL OUTER JOIN lexical_search l ON v.id = l.id
)
SELECT
    rc.id,
    rc.document_id,
    rc.file_name,
    rc.page_number,
    rc.section_title,
    rc.chunk_index,
    rc.has_table,
    rc.content,
    r.cosine_similarity,
    r.lexical_score,
    r.vec_rank,
    r.lex_rank,
    r.rrf_score
FROM rrf_combined r
INNER JOIN ready_chunks rc ON rc.id = r.chunk_id
ORDER BY r.rrf_score DESC, r.cosine_similarity DESC
LIMIT %s;
"""


class PostgresRepository:
    backend_name = "postgres"

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self._init_schema()

    def _connect(self):
        import psycopg
        from pgvector.psycopg import register_vector

        conn = psycopg.connect(self.database_url, autocommit=False, connect_timeout=2)
        register_vector(conn)
        return conn

    def _init_schema(self) -> None:
        import psycopg

        sql_path = Path(__file__).parent / "sql" / "001_init.sql"
        ddl = sql_path.read_text(encoding="utf-8")
        with psycopg.connect(
            self.database_url, autocommit=True, connect_timeout=2
        ) as conn:
            conn.execute(ddl)

    @staticmethod
    def _row_to_document(row) -> DocumentResponse:
        return DocumentResponse(
            id=row[0],
            workspace_id=row[1],
            file_name=row[2],
            file_ext=row[3],
            file_size_bytes=row[4],
            status=DocumentStatus(row[5]),
            page_count=row[6],
            chunk_count=row[7],
            error_code=row[8],
            error_message=row[9],
            created_at=row[10],
            updated_at=row[11],
        )

    def create_workspace(self, name: str) -> WorkspaceResponse:
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO workspaces (name)
                VALUES (%s)
                RETURNING id, name, created_at, last_active_at
                """,
                (name,),
            ).fetchone()
            conn.commit()
        assert row is not None
        return WorkspaceResponse(
            id=row[0], name=row[1], created_at=row[2], last_active_at=row[3]
        )

    def workspace_exists(self, workspace_id: UUID) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM workspaces WHERE id = %s", (workspace_id,)
            ).fetchone()
        return row is not None

    def touch_workspace(self, workspace_id: UUID) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE workspaces SET last_active_at = NOW() WHERE id = %s",
                (workspace_id,),
            )
            conn.commit()

    def cleanup_inactive_workspaces(self, max_age_days: int = 30) -> int:
        cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, max_age_days))
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM workspaces WHERE last_active_at < %s",
                (cutoff,),
            )
            conn.commit()
            return cur.rowcount or 0

    def find_document_by_hash(
        self, workspace_id: UUID, file_hash: str
    ) -> DocumentResponse | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, workspace_id, file_name, file_ext, file_size_bytes,
                       status, page_count, chunk_count, error_code, error_message,
                       created_at, updated_at
                FROM documents
                WHERE workspace_id = %s AND file_hash = %s
                """,
                (workspace_id, file_hash),
            ).fetchone()
        return self._row_to_document(row) if row else None

    def create_document(
        self,
        workspace_id: UUID,
        file_name: str,
        file_ext: str,
        file_size_bytes: int,
        file_hash: str,
    ) -> DocumentResponse:
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO documents (
                    workspace_id, file_name, file_ext, file_size_bytes, file_hash, status
                )
                VALUES (%s, %s, %s, %s, %s, 'pending')
                RETURNING id, workspace_id, file_name, file_ext, file_size_bytes,
                          status, page_count, chunk_count, error_code, error_message,
                          created_at, updated_at
                """,
                (workspace_id, file_name, file_ext, file_size_bytes, file_hash),
            ).fetchone()
            conn.commit()
        assert row is not None
        return self._row_to_document(row)

    def get_document(
        self, workspace_id: UUID, document_id: UUID
    ) -> DocumentResponse | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, workspace_id, file_name, file_ext, file_size_bytes,
                       status, page_count, chunk_count, error_code, error_message,
                       created_at, updated_at
                FROM documents
                WHERE workspace_id = %s AND id = %s
                """,
                (workspace_id, document_id),
            ).fetchone()
        return self._row_to_document(row) if row else None

    def list_documents(self, workspace_id: UUID) -> list[DocumentResponse]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, workspace_id, file_name, file_ext, file_size_bytes,
                       status, page_count, chunk_count, error_code, error_message,
                       created_at, updated_at
                FROM documents
                WHERE workspace_id = %s
                ORDER BY created_at DESC
                """,
                (workspace_id,),
            ).fetchall()
        return [self._row_to_document(r) for r in rows]

    def update_document_status(
        self,
        document_id: UUID,
        status: DocumentStatus,
        page_count: int | None = None,
        chunk_count: int | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE documents
                SET status = %s,
                    page_count = COALESCE(%s, page_count),
                    chunk_count = COALESCE(%s, chunk_count),
                    error_code = %s,
                    error_message = %s
                WHERE id = %s
                """,
                (
                    status.value,
                    page_count,
                    chunk_count,
                    error_code,
                    error_message,
                    document_id,
                ),
            )
            conn.commit()

    def replace_document_chunks(
        self,
        workspace_id: UUID,
        document_id: UUID,
        chunks: Sequence[ExtractedChunk],
        embeddings: np.ndarray,
    ) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM chunks WHERE document_id = %s", (document_id,))
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO chunks (
                        workspace_id, document_id, file_name, page_number,
                        section_title, chunk_index, has_table, token_count,
                        content, embedding
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    [
                        (
                            workspace_id,
                            document_id,
                            ch.file_name,
                            ch.page_number,
                            ch.section_title,
                            ch.chunk_index,
                            ch.has_table,
                            ch.token_count,
                            ch.content,
                            embeddings[i].tolist(),
                        )
                        for i, ch in enumerate(chunks)
                    ],
                )
            conn.commit()

    def delete_document(self, workspace_id: UUID, document_id: UUID) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM documents WHERE workspace_id = %s AND id = %s",
                (workspace_id, document_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def hybrid_search(
        self,
        workspace_id: UUID,
        query_embedding: np.ndarray | None,
        query_text: str,
        document_ids: list[UUID] | None,
        rrf_k: int,
        candidate_limit: int,
        final_limit: int,
    ) -> list[RetrievedChunkRow]:
        doc_ids_param = document_ids if document_ids else None
        if query_embedding is None:
            lexical_sql = """
            WITH ts_queries AS (
                SELECT
                    websearch_to_tsquery('portuguese', %s) AS q_pt,
                    websearch_to_tsquery('simple',     %s) AS q_simple
            )
            SELECT
                c.id,
                c.document_id,
                c.file_name,
                c.page_number,
                c.section_title,
                c.chunk_index,
                c.has_table,
                c.content,
                0.0::DOUBLE PRECISION AS cosine_similarity,
                GREATEST(
                    ts_rank_cd(c.tsv, tq.q_pt, 32),
                    ts_rank_cd(c.tsv, tq.q_simple, 32)
                )::DOUBLE PRECISION AS lexical_score,
                NULL::int AS vec_rank,
                ROW_NUMBER() OVER (
                    ORDER BY GREATEST(
                        ts_rank_cd(c.tsv, tq.q_pt, 32),
                        ts_rank_cd(c.tsv, tq.q_simple, 32)
                    ) DESC
                ) AS lex_rank
            FROM chunks c
            INNER JOIN documents d ON d.id = c.document_id
            CROSS JOIN ts_queries tq
            WHERE c.workspace_id = %s
              AND d.status = 'ready'
              AND (%s::uuid[] IS NULL OR c.document_id = ANY(%s::uuid[]))
              AND (c.tsv @@ tq.q_pt OR c.tsv @@ tq.q_simple)
            ORDER BY lexical_score DESC
            LIMIT %s;
            """
            with self._connect() as conn:
                rows = conn.execute(
                    lexical_sql,
                    (
                        query_text,
                        query_text,
                        workspace_id,
                        doc_ids_param,
                        doc_ids_param,
                        final_limit,
                    ),
                ).fetchall()
            return [
                RetrievedChunkRow(
                    id=r[0],
                    document_id=r[1],
                    file_name=r[2],
                    page_number=int(r[3]),
                    section_title=r[4],
                    chunk_index=int(r[5]),
                    has_table=bool(r[6]),
                    content=r[7],
                    cosine_similarity=0.0,
                    lexical_score=float(r[9]),
                    vec_rank=None,
                    lex_rank=int(r[11]),
                    rrf_score=1.0 / (rrf_k + int(r[11])),
                )
                for r in rows
            ]

        q_vec = query_embedding.tolist()
        with self._connect() as conn:
            try:
                conn.execute("SET LOCAL hnsw.ef_search = 64;")
            except Exception:
                pass
            try:
                conn.execute("SET LOCAL hnsw.iterative_scan = strict_order;")
            except Exception:
                pass
            rows = conn.execute(
                HYBRID_RRF_SQL,
                (
                    workspace_id,
                    doc_ids_param,
                    doc_ids_param,
                    q_vec,
                    q_vec,
                    q_vec,
                    candidate_limit,
                    query_text,
                    query_text,
                    candidate_limit,
                    rrf_k,
                    rrf_k,
                    final_limit,
                ),
            ).fetchall()
        return [
            RetrievedChunkRow(
                id=r[0],
                document_id=r[1],
                file_name=r[2],
                page_number=r[3],
                section_title=r[4],
                chunk_index=r[5],
                has_table=bool(r[6]),
                content=r[7],
                cosine_similarity=float(r[8]),
                lexical_score=float(r[9]),
                vec_rank=int(r[10]) if r[10] is not None else None,
                lex_rank=int(r[11]) if r[11] is not None else None,
                rrf_score=float(r[12]),
            )
            for r in rows
        ]


# ============================================================================
# 2. SQLite Local Fallback (Dev imediato sem Docker/Postgres rodando)
# ============================================================================


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


@dataclass
class _WorkspaceSearchIndex:
    rows: list[tuple]
    norm_vecs: np.ndarray
    bm25: BM25Index


class SqliteRepository:
    backend_name = "sqlite"

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._search_cache: dict[str, _WorkspaceSearchIndex] = {}
        self._init_schema()

    def _invalidate_cache(self, workspace_id: UUID | str | None = None) -> None:
        if workspace_id is None:
            self._search_cache.clear()
        else:
            self._search_cache.pop(str(workspace_id), None)

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        try:
            conn.execute("PRAGMA foreign_keys = ON;")
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS workspaces (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    last_active_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
                    file_name TEXT NOT NULL,
                    file_ext TEXT NOT NULL,
                    file_size_bytes INTEGER NOT NULL,
                    file_hash TEXT NOT NULL,
                    page_count INTEGER,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending',
                    error_code TEXT,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE (workspace_id, file_hash)
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
                    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    file_name TEXT NOT NULL,
                    page_number INTEGER NOT NULL DEFAULT 1,
                    section_title TEXT NOT NULL DEFAULT 'Geral',
                    chunk_index INTEGER NOT NULL,
                    has_table INTEGER NOT NULL DEFAULT 0,
                    token_count INTEGER NOT NULL DEFAULT 0,
                    content TEXT NOT NULL,
                    embedding BLOB NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE (document_id, chunk_index)
                );

                CREATE INDEX IF NOT EXISTS idx_sqlite_docs_ws
                    ON documents (workspace_id, status);
                CREATE INDEX IF NOT EXISTS idx_sqlite_chunks_ws_doc
                    ON chunks (workspace_id, document_id);
                """
            )
            conn.commit()

    @staticmethod
    def _row_to_document(row) -> DocumentResponse:
        return DocumentResponse(
            id=UUID(row[0]),
            workspace_id=UUID(row[1]),
            file_name=row[2],
            file_ext=row[3],
            file_size_bytes=row[4],
            status=DocumentStatus(row[5]),
            page_count=row[6],
            chunk_count=row[7],
            error_code=row[8],
            error_message=row[9],
            created_at=_parse_iso(row[10]),
            updated_at=_parse_iso(row[11]),
        )

    def create_workspace(self, name: str) -> WorkspaceResponse:
        ws_id = uuid4()
        now = _utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO workspaces (id, name, created_at, last_active_at) VALUES (?, ?, ?, ?)",
                (str(ws_id), name, now, now),
            )
            conn.commit()
        dt = _parse_iso(now)
        return WorkspaceResponse(id=ws_id, name=name, created_at=dt, last_active_at=dt)

    def workspace_exists(self, workspace_id: UUID) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM workspaces WHERE id = ?", (str(workspace_id),)
            ).fetchone()
        return row is not None

    def touch_workspace(self, workspace_id: UUID) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE workspaces SET last_active_at = ? WHERE id = ?",
                (_utc_now_iso(), str(workspace_id)),
            )
            conn.commit()

    def cleanup_inactive_workspaces(self, max_age_days: int = 30) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, max_age_days))).isoformat()
        with self._lock, self._connect() as conn:
            expired_rows = conn.execute(
                "SELECT id FROM workspaces WHERE last_active_at < ?",
                (cutoff,),
            ).fetchall()
            if not expired_rows:
                return 0
            cur = conn.execute(
                "DELETE FROM workspaces WHERE last_active_at < ?",
                (cutoff,),
            )
            conn.commit()
            for (ws_id,) in expired_rows:
                self._invalidate_cache(ws_id)
            return cur.rowcount or 0

    def find_document_by_hash(
        self, workspace_id: UUID, file_hash: str
    ) -> DocumentResponse | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, workspace_id, file_name, file_ext, file_size_bytes,
                       status, page_count, chunk_count, error_code, error_message,
                       created_at, updated_at
                FROM documents
                WHERE workspace_id = ? AND file_hash = ?
                """,
                (str(workspace_id), file_hash),
            ).fetchone()
        return self._row_to_document(row) if row else None

    def create_document(
        self,
        workspace_id: UUID,
        file_name: str,
        file_ext: str,
        file_size_bytes: int,
        file_hash: str,
    ) -> DocumentResponse:
        doc_id = uuid4()
        now = _utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    id, workspace_id, file_name, file_ext, file_size_bytes,
                    file_hash, status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    str(doc_id),
                    str(workspace_id),
                    file_name,
                    file_ext,
                    file_size_bytes,
                    file_hash,
                    now,
                    now,
                ),
            )
            conn.commit()
        dt = _parse_iso(now)
        return DocumentResponse(
            id=doc_id,
            workspace_id=workspace_id,
            file_name=file_name,
            file_ext=file_ext,  # type: ignore[arg-type]
            file_size_bytes=file_size_bytes,
            status=DocumentStatus.PENDING,
            page_count=None,
            chunk_count=0,
            error_code=None,
            error_message=None,
            created_at=dt,
            updated_at=dt,
        )

    def get_document(
        self, workspace_id: UUID, document_id: UUID
    ) -> DocumentResponse | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, workspace_id, file_name, file_ext, file_size_bytes,
                       status, page_count, chunk_count, error_code, error_message,
                       created_at, updated_at
                FROM documents
                WHERE workspace_id = ? AND id = ?
                """,
                (str(workspace_id), str(document_id)),
            ).fetchone()
        return self._row_to_document(row) if row else None

    def list_documents(self, workspace_id: UUID) -> list[DocumentResponse]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, workspace_id, file_name, file_ext, file_size_bytes,
                       status, page_count, chunk_count, error_code, error_message,
                       created_at, updated_at
                FROM documents
                WHERE workspace_id = ?
                ORDER BY created_at DESC
                """,
                (str(workspace_id),),
            ).fetchall()
        return [self._row_to_document(r) for r in rows]

    def update_document_status(
        self,
        document_id: UUID,
        status: DocumentStatus,
        page_count: int | None = None,
        chunk_count: int | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        with self._lock, self._connect() as conn:
            ws_row = conn.execute(
                "SELECT workspace_id FROM documents WHERE id = ?",
                (str(document_id),),
            ).fetchone()
            conn.execute(
                """
                UPDATE documents
                SET status = ?,
                    page_count = COALESCE(?, page_count),
                    chunk_count = COALESCE(?, chunk_count),
                    error_code = ?,
                    error_message = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    status.value,
                    page_count,
                    chunk_count,
                    error_code,
                    error_message,
                    _utc_now_iso(),
                    str(document_id),
                ),
            )
            conn.commit()
            if ws_row is not None:
                self._invalidate_cache(ws_row[0])
            else:
                self._invalidate_cache()

    def replace_document_chunks(
        self,
        workspace_id: UUID,
        document_id: UUID,
        chunks: Sequence[ExtractedChunk],
        embeddings: np.ndarray,
    ) -> None:
        now = _utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM chunks WHERE document_id = ?", (str(document_id),))
            conn.executemany(
                """
                INSERT INTO chunks (
                    id, workspace_id, document_id, file_name, page_number,
                    section_title, chunk_index, has_table, token_count,
                    content, embedding, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        str(uuid4()),
                        str(workspace_id),
                        str(document_id),
                        ch.file_name,
                        ch.page_number,
                        ch.section_title,
                        ch.chunk_index,
                        int(ch.has_table),
                        ch.token_count,
                        ch.content,
                        embeddings[i].astype(np.float32).tobytes(),
                        now,
                    )
                    for i, ch in enumerate(chunks)
                ],
            )
            conn.commit()
            self._invalidate_cache(workspace_id)

    def delete_document(self, workspace_id: UUID, document_id: UUID) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM documents WHERE workspace_id = ? AND id = ?",
                (str(workspace_id), str(document_id)),
            )
            conn.commit()
            if cur.rowcount > 0:
                self._invalidate_cache(workspace_id)
                return True
            return False

    def _get_or_build_search_index(self, workspace_id: UUID) -> _WorkspaceSearchIndex | None:
        ws_key = str(workspace_id)
        with self._lock:
            cached = self._search_cache.get(ws_key)
            if cached is not None:
                return cached

            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT c.id, c.document_id, c.file_name, c.page_number,
                           c.section_title, c.chunk_index, c.has_table,
                           c.content, c.embedding
                    FROM chunks c
                    INNER JOIN documents d ON d.id = c.document_id
                    WHERE c.workspace_id = ?
                      AND d.status = 'ready'
                    """,
                    (ws_key,),
                ).fetchall()

            if not rows:
                return None

            vecs = np.vstack([np.frombuffer(r[8], dtype=np.float32) for r in rows])
            norms = np.linalg.norm(vecs, axis=1, keepdims=True)
            norm_vecs = vecs / np.maximum(norms, 1e-12)
            bm25 = BM25Index([(r[4], r[7]) for r in rows])
            idx = _WorkspaceSearchIndex(rows=rows, norm_vecs=norm_vecs, bm25=bm25)
            self._search_cache[ws_key] = idx
            return idx

    def hybrid_search(
        self,
        workspace_id: UUID,
        query_embedding: np.ndarray | None,
        query_text: str,
        document_ids: list[UUID] | None,
        rrf_k: int,
        candidate_limit: int,
        final_limit: int,
    ) -> list[RetrievedChunkRow]:
        index = self._get_or_build_search_index(workspace_id)
        if index is None or not index.rows:
            return []

        rows = index.rows
        allowed_set: set[int] | None = None
        if document_ids:
            doc_id_strs = {str(d) for d in document_ids}
            allowed_set = {i for i, r in enumerate(rows) if r[1] in doc_id_strs}
            if not allowed_set:
                return []

        vec_ranks: dict[int, tuple[int, float]] = {}
        sims: np.ndarray | None = None
        if query_embedding is not None:
            q_vec = query_embedding.astype(np.float32)
            q_vec = q_vec / max(float(np.linalg.norm(q_vec)), 1e-12)
            sims = index.norm_vecs @ q_vec
            if allowed_set is not None:
                allowed_list = sorted(allowed_set)
                sub_sims = sims[allowed_list]
                order = np.argsort(-sub_sims)[:candidate_limit]
                top_vec_idx = [allowed_list[int(o)] for o in order]
            else:
                top_vec_idx = [int(i) for i in np.argsort(-sims)[:candidate_limit]]

            vec_ranks = {
                idx: (rank + 1, float(sims[idx]))
                for rank, idx in enumerate(top_vec_idx)
            }

        lex_hits = index.bm25.rank(
            query_text,
            top_k=candidate_limit,
            allowed_indices=allowed_set,
        )
        lex_ranks = {
            idx: (rank + 1, score) for rank, (idx, score) in enumerate(lex_hits)
        }

        candidate_ids = set(vec_ranks.keys()) | set(lex_ranks.keys())
        fused: list[RetrievedChunkRow] = []
        for idx in candidate_ids:
            r = rows[idx]
            default_sim = float(sims[idx]) if sims is not None else 0.0
            v_rank, v_sim = vec_ranks.get(idx, (None, default_sim))
            l_rank, l_score = lex_ranks.get(idx, (None, 0.0))
            rrf = (1.0 / (rrf_k + v_rank) if v_rank else 0.0) + (
                1.0 / (rrf_k + l_rank) if l_rank else 0.0
            )
            fused.append(
                RetrievedChunkRow(
                    id=UUID(r[0]),
                    document_id=UUID(r[1]),
                    file_name=r[2],
                    page_number=int(r[3]),
                    section_title=r[4],
                    chunk_index=int(r[5]),
                    has_table=bool(r[6]),
                    content=r[7],
                    cosine_similarity=v_sim,
                    lexical_score=l_score,
                    vec_rank=v_rank,
                    lex_rank=l_rank,
                    rrf_score=rrf,
                )
            )

        fused.sort(key=lambda item: (item.rrf_score, item.cosine_similarity, item.lexical_score), reverse=True)
        return fused[:final_limit]


def create_repository(settings: Settings) -> StorageRepository:
    if settings.database_url.startswith("sqlite://"):
        path_part = settings.database_url.removeprefix("sqlite:///")
        return SqliteRepository(Path(path_part) if path_part else settings.sqlite_db_path)

    try:
        repo = PostgresRepository(settings.database_url)
        logger.info("Conectado ao PostgreSQL + pgvector.")
        return repo
    except Exception as exc:
        if not settings.allow_sqlite_fallback:
            raise
        logger.warning(
            "PostgreSQL indisponível (%s). Usando fallback local SQLite em %s.",
            exc,
            settings.sqlite_db_path,
        )
        return SqliteRepository(settings.sqlite_db_path)
