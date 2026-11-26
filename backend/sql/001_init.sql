-- sempausa-rpg (V1 MVP) — Schema PostgreSQL 16+ com pgvector + FTS
-- Fonte de verdade: .specs/01-database-schema.md

CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "vector";

CREATE TABLE IF NOT EXISTS workspaces (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(120) NOT NULL DEFAULT 'Minha Mesa',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_active_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_workspaces_last_active_at
    ON workspaces (last_active_at);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'document_status') THEN
        CREATE TYPE document_status AS ENUM (
            'pending',
            'processing',
            'ready',
            'error'
        );
    END IF;
END$$;

CREATE TABLE IF NOT EXISTS documents (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    file_name       VARCHAR(255) NOT NULL,
    file_ext        VARCHAR(16) NOT NULL CHECK (file_ext IN ('pdf', 'docx', 'html', 'md', 'txt')),
    file_size_bytes BIGINT NOT NULL CHECK (file_size_bytes > 0),
    file_hash       CHAR(64) NOT NULL,
    page_count      INTEGER CHECK (page_count >= 0),
    chunk_count     INTEGER NOT NULL DEFAULT 0,
    status          document_status NOT NULL DEFAULT 'pending',
    error_code      VARCHAR(64),
    error_message   TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_documents_workspace_hash UNIQUE (workspace_id, file_hash)
);

CREATE INDEX IF NOT EXISTS idx_documents_workspace_status
    ON documents (workspace_id, status);

CREATE TABLE IF NOT EXISTS chunks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    document_id     UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    file_name       VARCHAR(255) NOT NULL,
    page_number     INTEGER NOT NULL DEFAULT 1,
    section_title   VARCHAR(255) NOT NULL DEFAULT 'Geral',
    chunk_index     INTEGER NOT NULL,
    has_table       BOOLEAN NOT NULL DEFAULT FALSE,
    token_count     INTEGER NOT NULL DEFAULT 0,
    content         TEXT NOT NULL,
    embedding       vector(768) NOT NULL,
    tsv             tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('portuguese', coalesce(section_title, '')), 'A') ||
        setweight(to_tsvector('simple',     coalesce(section_title, '')), 'A') ||
        setweight(to_tsvector('portuguese', coalesce(content, '')),       'B') ||
        setweight(to_tsvector('simple',     coalesce(content, '')),       'C')
    ) STORED,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_chunks_document_order UNIQUE (document_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_chunks_workspace_document
    ON chunks (workspace_id, document_id);

CREATE INDEX IF NOT EXISTS idx_chunks_tsv_gin
    ON chunks USING GIN (tsv);

CREATE INDEX IF NOT EXISTS idx_chunks_embedding_hnsw
    ON chunks USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_documents_updated_at ON documents;
CREATE TRIGGER trg_documents_updated_at
    BEFORE UPDATE ON documents
    FOR EACH ROW
    EXECUTE FUNCTION set_updated_at();
