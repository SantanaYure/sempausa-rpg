# 01 — Schema de Banco de Dados (PostgreSQL + `pgvector` + FTS)

Este documento define o modelo relacional, índices vetoriais/lexicais e a query de busca híbrida (RRF — *Reciprocal Rank Fusion*) do **sempausa-rpg (V1 MVP)**.

A modelagem foi desenhada para operar **sem login na V1** (isolamento via `workspace_id` anônimo persistido no `localStorage`), mantendo compatibilidade direta para evolução na V2 (`workspaces` → `tables` / Mesas compartilhadas com autenticação).

---

## 1. Extensões Necessárias

```sql
CREATE EXTENSION IF NOT EXISTS "pgcrypto";  -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS "vector";    -- pgvector (busca vetorial)
```

> **Dimensão dos Embeddings:** O modelo padrão configurado na V1 é o `gemini-embedding-001` da Google Gemini API com `output_dimensionality=768` (MRL), gerando vetores de **768 dimensões** (`vector(768)`). Caso o modelo ou dimensionalidade sejam alterados no futuro via `.env`, a dimensão da coluna e do índice HNSW deverá acompanhar o novo valor.

---

## 2. DDL Completo (PostgreSQL 16+)

```sql
-- ============================================================================
-- 1. WORKSPACES (Sessões Anônimas na V1 -> Base para "Mesas" na V2)
-- ============================================================================
CREATE TABLE workspaces (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(120) NOT NULL DEFAULT 'Minha Mesa',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_active_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Índice para rotina de expiração (TTL de 30 dias por inatividade)
CREATE INDEX idx_workspaces_last_active_at
    ON workspaces (last_active_at);


-- ============================================================================
-- 2. DOCUMENTS (Livros de Regras e Regras da Casa por Workspace)
-- ============================================================================
CREATE TYPE document_status AS ENUM (
    'pending',      -- Recebido, aguardando worker
    'processing',   -- Extraindo texto/tabelas e gerando embeddings
    'ready',        -- Indexado e pronto para consultas
    'error'         -- Falha (ex: PDF escaneado, corrompido ou erro de API)
);

CREATE TABLE documents (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    file_name       VARCHAR(255) NOT NULL,
    file_ext        VARCHAR(16) NOT NULL CHECK (file_ext IN ('pdf', 'docx', 'html', 'md', 'txt')),
    file_size_bytes BIGINT NOT NULL CHECK (file_size_bytes > 0),
    file_hash       CHAR(64) NOT NULL, -- SHA-256 para evitar duplicidade no mesmo workspace
    page_count      INTEGER CHECK (page_count >= 0),
    chunk_count     INTEGER NOT NULL DEFAULT 0,
    status          document_status NOT NULL DEFAULT 'pending',
    error_code      VARCHAR(64),       -- Ex: 'SCANNED_PDF', 'PARSE_FAILED', 'EMBEDDING_FAILED'
    error_message   TEXT,              -- Mensagem amigável exibida na UI
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_documents_workspace_hash UNIQUE (workspace_id, file_hash)
);

CREATE INDEX idx_documents_workspace_status
    ON documents (workspace_id, status);


-- ============================================================================
-- 3. CHUNKS (Trechos Estruturais Indexados para Busca Híbrida)
-- ============================================================================
CREATE TABLE chunks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    document_id     UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    file_name       VARCHAR(255) NOT NULL,   -- Desnormalizado para leitura rápida nas citações
    page_number     INTEGER NOT NULL DEFAULT 1,
    section_title   VARCHAR(255) NOT NULL DEFAULT 'Geral',
    chunk_index     INTEGER NOT NULL,        -- Ordem sequencial do chunk dentro do documento
    has_table       BOOLEAN NOT NULL DEFAULT FALSE,
    token_count     INTEGER NOT NULL DEFAULT 0,
    content         TEXT NOT NULL,

    -- Embedding vetorial (Gemini text-embedding-004 = 768 dims)
    embedding       vector(768) NOT NULL,

    -- Vetor Full-Text Search (FTS) híbrido:
    -- Combina stemming em português ('portuguese') + termos exatos ('simple')
    -- para acertar siglas (CA, CD, PV), nomes em inglês e termos de RPG.
    tsv             tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('portuguese', coalesce(section_title, '')), 'A') ||
        setweight(to_tsvector('simple',     coalesce(section_title, '')), 'A') ||
        setweight(to_tsvector('portuguese', coalesce(content, '')),       'B') ||
        setweight(to_tsvector('simple',     coalesce(content, '')),       'C')
    ) STORED,

    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_chunks_document_order UNIQUE (document_id, chunk_index)
);

-- Índice composto para filtragem obrigatória por workspace e opcional por documento
CREATE INDEX idx_chunks_workspace_document
    ON chunks (workspace_id, document_id);

-- Índice GIN para Full-Text Search (busca lexical / BM25-like)
CREATE INDEX idx_chunks_tsv_gin
    ON chunks USING GIN (tsv);

-- Índice HNSW (pgvector) para busca vetorial aproximada com distância de cosseno
-- HNSW escolhido sobre IVFFlat por não exigir treino prévio e manter alto recall
-- mesmo com inserções incrementais de livros.
CREATE INDEX idx_chunks_embedding_hnsw
    ON chunks USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);
```

### Trigger de `updated_at` em `documents`

```sql
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_documents_updated_at
    BEFORE UPDATE ON documents
    FOR EACH ROW
    EXECUTE FUNCTION set_updated_at();
```

---

## 3. Query SQL Exata — Busca Híbrida com RRF (*Reciprocal Rank Fusion*)

A query abaixo executa duas buscas independentes dentro do `workspace_id` (apenas em documentos com `status = 'ready'` e opcionalmente filtrada por uma lista de `document_ids`):

1. **Busca Vetorial (`vector_search`)**: Top-20 chunks mais próximos por distância de cosseno (`<=>`).
2. **Busca Lexical (`lexical_search`)**: Top-20 chunks que batem com a consulta via `websearch_to_tsquery` (em `portuguese` e `simple`), ranqueados com `ts_rank_cd`.
3. **Fusão (`rrf_combined`)**: Calcula o score RRF com constante de suavização `k = 60`:

$$\text{RRF}(d) = \frac{1}{k + \text{rank}_{\text{vec}}(d)} + \frac{1}{k + \text{rank}_{\text{lex}}(d)}$$

### Parâmetros da Query
* `$1` (`UUID`): `workspace_id`
* `$2` (`vector(768)`): embedding da pergunta do usuário
* `$3` (`TEXT`): texto bruto da pergunta do usuário
* `$4` (`UUID[]` ou `NULL`): filtro opcional de `document_ids` (se `NULL`, busca em todos os livros prontos do workspace)
* `$5` (`INTEGER`): `rrf_k` (padrão: `60`)
* `$6` (`INTEGER`): `candidate_limit` por braço de busca (padrão: `20`)
* `$7` (`INTEGER`): `final_limit` de chunks retornados ao LLM (padrão: `8`)

```sql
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
    WHERE c.workspace_id = $1
      AND d.status = 'ready'
      AND ($4::uuid[] IS NULL OR c.document_id = ANY($4::uuid[]))
),
vector_search AS (
    SELECT
        rc.id,
        (1.0 - (rc.embedding <=> $2))::DOUBLE PRECISION AS cosine_similarity,
        ROW_NUMBER() OVER (ORDER BY rc.embedding <=> $2 ASC) AS vec_rank
    FROM ready_chunks rc
    ORDER BY rc.embedding <=> $2 ASC
    LIMIT $6
),
ts_queries AS (
    SELECT
        websearch_to_tsquery('portuguese', $3) AS q_pt,
        websearch_to_tsquery('simple',     $3) AS q_simple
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
    LIMIT $6
),
rrf_combined AS (
    SELECT
        COALESCE(v.id, l.id) AS chunk_id,
        COALESCE(v.cosine_similarity, 0.0) AS cosine_similarity,
        COALESCE(l.lexical_score, 0.0) AS lexical_score,
        v.vec_rank,
        l.lex_rank,
        (
            COALESCE(1.0 / ($5 + v.vec_rank), 0.0) +
            COALESCE(1.0 / ($5 + l.lex_rank), 0.0)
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
LIMIT $7;
```

> **Nota de Performance (`pgvector` HNSW):** Em consultas filtradas por `workspace_id` quando o banco crescer com muitos workspaces, configurar `SET LOCAL hnsw.iterative_scan = strict_order;` (disponível no `pgvector >= 0.8.0`) e `SET LOCAL hnsw.ef_search = 64;` na transação da busca para garantir que o filtro por `workspace_id` não devolva menos que `candidate_limit` candidatos.

---

## 4. Política de Retenção (TTL) e Evolução para V2

### Limpeza de Workspaces Inativos (Job Diário)
Toda consulta (`POST /chat/stream`) ou upload atualiza `workspaces.last_active_at = NOW()`. Um job agendado remove workspaces inativos há mais de 30 dias (o `ON DELETE CASCADE` limpa automaticamente `documents` e `chunks`):

```sql
DELETE FROM workspaces
WHERE last_active_at < NOW() - INTERVAL '30 days';
```

### Caminho de Migração para V2 (Mesas & Usuários)
Na V2, basta adicionar `users`, `table_members` e `query_history`, vinculando `owner_id` à tabela `workspaces` (ou renomeando conceitualmente para `tables`). Nenhuma alteração estrutural é necessária nas tabelas `documents`, `chunks` ou na query de busca híbrida.
