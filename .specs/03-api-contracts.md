# 03 — Contratos de API REST & Streaming SSE

Este documento especifica os endpoints REST, os schemas **Pydantic v2** (Backend) e **TypeScript** (Frontend), os códigos de erro padronizados e o protocolo exato de **Server-Sent Events (SSE)** do **sempausa-rpg (V1 MVP)**.

---

## 1. Convenções Gerais

* **Prefixo da API:** `/api/v1`
* **Formato:** `application/json` (exceto upload `multipart/form-data` e streaming `text/event-stream`).
* **Identificação da Sessão (V1 sem login):**
  * Todos os endpoints de documentos e chat exigem o cabeçalho HTTP:
    `X-Workspace-ID: <uuid>`
  * Se o cabeçalho estiver ausente ou inválido → `400 Bad Request` (`INVALID_WORKSPACE_ID`).
  * Se o workspace não existir no banco → `404 Not Found` (`WORKSPACE_NOT_FOUND`). O frontend deve detectar esse erro, criar um novo workspace via `POST /api/v1/workspaces` e atualizar o `localStorage`.

### Formato Padrão de Erro JSON
```json
{
  "error": {
    "code": "SCANNED_PDF",
    "message": "Este PDF parece ser escaneado (somente imagem) e não possui texto selecionável.",
    "details": null
  }
}
```

---

## 2. Mapa de Endpoints

| Método | Rota | Descrição | Header `X-Workspace-ID` |
| :--- | :--- | :--- | :---: |
| `POST` | `/api/v1/workspaces` | Cria um novo workspace anônimo | Opcional |
| `POST` | `/api/v1/documents/upload` | Recebe arquivo e dispara ingestão em background | Obrigatório |
| `GET` | `/api/v1/documents/{id}/status` | Consulta o status de processamento de um arquivo | Obrigatório |
| `GET` | `/api/v1/documents` | Lista todos os documentos do workspace | Obrigatório |
| `DELETE` | `/api/v1/documents/{id}` | Remove um documento e seus chunks em cascata | Obrigatório |
| `POST` | `/api/v1/chat/stream` | Executa RAG híbrido e transmite resposta via SSE | Obrigatório |

---

## 3. Detalhamento dos Endpoints

### 3.1. `POST /api/v1/workspaces`
Cria um workspace anônimo na primeira visita do usuário.

* **Request Body (opcional):**
```json
{
  "name": "Mesa de Quinta"
}
```
* **Response `201 Created`:**
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "name": "Mesa de Quinta",
  "created_at": "2026-11-18T22:50:00Z",
  "last_active_at": "2026-11-18T22:50:00Z"
}
```

---

### 3.2. `POST /api/v1/documents/upload`
Recebe um arquivo (`multipart/form-data`, campo `file`), valida extensão/tamanho/duplicidade (SHA-256), salva o registro com `status = "pending"` e agenda o pipeline de ingestão em background (`BackgroundTasks`).

* **Headers:** `X-Workspace-ID: <uuid>`, `Content-Type: multipart/form-data`
* **Form Field:** `file` (`.pdf`, `.docx`, `.html`, `.htm`, `.md`, `.txt`, máx. `50 MB`)
* **Response `202 Accepted`:**
```json
{
  "id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "workspace_id": "550e8400-e29b-41d4-a716-446655440000",
  "file_name": "Livro_Basico_RPG.pdf",
  "file_ext": "pdf",
  "file_size_bytes": 18450210,
  "status": "pending",
  "page_count": null,
  "chunk_count": 0,
  "error_code": null,
  "error_message": null,
  "created_at": "2026-11-18T22:52:00Z",
  "updated_at": "2026-11-18T22:52:00Z"
}
```
* **Erros possíveis:**
  * `400` `UNSUPPORTED_FILE_TYPE`: extensão fora da lista permitida.
  * `409` `DUPLICATE_DOCUMENT`: mesmo hash SHA-256 já carregado neste workspace (retorna `details.document_id` do existente).
  * `413` `FILE_TOO_LARGE`: arquivo excede `50 MB`.

---

### 3.3. `GET /api/v1/documents/{id}/status`
Usado pelo frontend em polling leve (a cada `1.5s`) enquanto `status` for `pending` ou `processing`.

* **Headers:** `X-Workspace-ID: <uuid>`
* **Response `200 OK`:**
```json
{
  "id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "file_name": "Livro_Basico_RPG.pdf",
  "status": "processing",
  "stage": "embedding",
  "page_count": 320,
  "chunk_count": 485,
  "error_code": null,
  "error_message": null,
  "updated_at": "2026-11-18T22:52:12Z"
}
```
> `stage` é informativo para a barra de progresso da UI: `"queued" | "validating" | "extracting" | "chunking" | "embedding" | "completed" | "failed"`.
* **Erros:** `404` `DOCUMENT_NOT_FOUND` (se não existir ou pertencer a outro workspace).

---

### 3.4. `GET /api/v1/documents`
Retorna todos os documentos do workspace ordenados por `created_at DESC`.

* **Headers:** `X-Workspace-ID: <uuid>`
* **Response `200 OK`:**
```json
{
  "workspace_id": "550e8400-e29b-41d4-a716-446655440000",
  "documents": [
    {
      "id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
      "workspace_id": "550e8400-e29b-41d4-a716-446655440000",
      "file_name": "Livro_Basico_RPG.pdf",
      "file_ext": "pdf",
      "file_size_bytes": 18450210,
      "status": "ready",
      "page_count": 320,
      "chunk_count": 485,
      "error_code": null,
      "error_message": null,
      "created_at": "2026-11-18T22:52:00Z",
      "updated_at": "2026-11-18T22:52:25Z"
    }
  ]
}
```

---

### 3.5. `DELETE /api/v1/documents/{id}`
Remove o documento e todos os seus chunks (via `ON DELETE CASCADE`).

* **Headers:** `X-Workspace-ID: <uuid>`
* **Response `204 No Content`** (corpo vazio).
* **Erros:** `404` `DOCUMENT_NOT_FOUND`.

---

### 3.6. `POST /api/v1/chat/stream`
Executa a busca híbrida (vetorial + FTS + RRF) sobre os documentos `ready` do workspace e transmite a resposta gerada pelo Gemini via **Server-Sent Events (SSE)**.

* **Headers:** `X-Workspace-ID: <uuid>`, `Accept: text/event-stream`
* **Request Body:**
```json
{
  "question": "Como funciona agarrar e qual teste o alvo faz para escapar?",
  "document_ids": null
}
```
> `document_ids`: lista opcional de UUIDs para restringir a busca a livros específicos (ex.: apenas o Livro Básico ou apenas Regras da Casa). Quando `null` ou omitido, busca em todos os documentos `ready` do workspace.

* **Response Headers:**
  * `Content-Type: text/event-stream; charset=utf-8`
  * `Cache-Control: no-cache`
  * `Connection: keep-alive`
  * `X-Accel-Buffering: no` (evita buffering em proxies reversos como Nginx)

---

## 4. Protocolo Exato de Eventos SSE (`POST /api/v1/chat/stream`)

Cada evento segue o formato padrão SSE (`event: <nome>\ndata: <json>\n\n`). Existem exatamente **4 tipos de evento**:

### 4.1. `token`
Emitido incrementalmente durante o streaming do LLM (ou uma única vez no short-circuit de recusa quando nenhum trecho relevante é encontrado).
```text
event: token
data: {"text": "### Resumo Direto (TL;DR)\nPara agarrar um alvo, "}

event: token
data: {"text": "o atacante faz uma manobra de combate..."}
```

### 4.2. `sources`
Emitido **uma única vez** após o último `token` (ou antes do `done`), contendo os trechos originais citáveis para o frontend renderizar os cards expansíveis de fontes (arquivo, seção, página e trecho literal).
```text
event: sources
data: {"grounded": true, "sources": [{"chunk_id": "11111111-1111-1111-1111-111111111111", "document_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d", "file_name": "Livro_Basico_RPG.pdf", "section_title": "Manobras de Combate", "page_number": 234, "excerpt": "Agarrar: Você usa uma mão livre para segurar uma criatura...", "score": 0.0318, "cosine_similarity": 0.812}]}
```
> Quando a regra não é encontrada (`short-circuit` ou recusa), `grounded` é `false` e `sources` pode vir vazio (`[]`).

### 4.3. `error`
Emitido caso ocorra falha durante a geração/streaming (ex.: timeout da Gemini API ou erro interno) após o stream HTTP `200 OK` já ter sido aberto.
```text
event: error
data: {"code": "LLM_STREAM_ERROR", "message": "Falha ao gerar resposta. Tente novamente em instantes."}
```

### 4.4. `done`
Evento terminal obrigatório que sinaliza o encerramento limpo do stream, trazendo métricas úteis de latência.
```text
event: done
data: {"latency_ms": 1420, "ttft_ms": 680, "model": "gemini-3.5-flash-lite"}
```

### Sequência Esperada
```mermaid
sequenceDiagram
    participant UI as Frontend (fetch + ReadableStream)
    participant API as FastAPI (/chat/stream)
    UI->>API: POST /api/v1/chat/stream (X-Workspace-ID)
    loop Durante geração do Gemini
        API-->>UI: event: token { text }
    end
    API-->>UI: event: sources { grounded, sources[] }
    API-->>UI: event: done { latency_ms, ttft_ms, model }
```

---

## 5. Schemas Pydantic v2 (Backend — Python)

```python
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, Field


class DocumentStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    ERROR = "error"


class ProcessingStage(StrEnum):
    QUEUED = "queued"
    VALIDATING = "validating"
    EXTRACTING = "extracting"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    COMPLETED = "completed"
    FAILED = "failed"


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(default="Minha Mesa", min_length=1, max_length=120)


class WorkspaceResponse(BaseModel):
    id: UUID
    name: str
    created_at: datetime
    last_active_at: datetime


class DocumentResponse(BaseModel):
    id: UUID
    workspace_id: UUID
    file_name: str
    file_ext: Literal["pdf", "docx", "html", "md", "txt"]
    file_size_bytes: int
    status: DocumentStatus
    page_count: int | None = None
    chunk_count: int = 0
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class DocumentStatusResponse(BaseModel):
    id: UUID
    file_name: str
    status: DocumentStatus
    stage: ProcessingStage
    page_count: int | None = None
    chunk_count: int = 0
    error_code: str | None = None
    error_message: str | None = None
    updated_at: datetime


class DocumentListResponse(BaseModel):
    workspace_id: UUID
    documents: list[DocumentResponse]


class ChatStreamRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)
    document_ids: list[UUID] | None = None


class SourceCitation(BaseModel):
    chunk_id: UUID
    document_id: UUID
    file_name: str
    section_title: str
    page_number: int
    excerpt: str
    score: float
    cosine_similarity: float


class SSETokenPayload(BaseModel):
    text: str


class SSESourcesPayload(BaseModel):
    grounded: bool
    sources: list[SourceCitation]


class SSEErrorPayload(BaseModel):
    code: str
    message: str


class SSEDonePayload(BaseModel):
    latency_ms: int
    ttft_ms: int
    model: str
```

---

## 6. Interfaces TypeScript (Frontend — React)

```typescript
export type DocumentStatus = "pending" | "processing" | "ready" | "error";

export type ProcessingStage =
  | "queued"
  | "validating"
  | "extracting"
  | "chunking"
  | "embedding"
  | "completed"
  | "failed";

export type SupportedFileExt = "pdf" | "docx" | "html" | "md" | "txt";

export interface ApiErrorResponse {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown> | null;
  };
}

export interface Workspace {
  id: string;
  name: string;
  created_at: string;
  last_active_at: string;
}

export interface DocumentItem {
  id: string;
  workspace_id: string;
  file_name: string;
  file_ext: SupportedFileExt;
  file_size_bytes: number;
  status: DocumentStatus;
  page_count: number | null;
  chunk_count: number;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentStatusItem {
  id: string;
  file_name: string;
  status: DocumentStatus;
  stage: ProcessingStage;
  page_count: number | null;
  chunk_count: number;
  error_code: string | null;
  error_message: string | null;
  updated_at: string;
}

export interface DocumentListResponse {
  workspace_id: string;
  documents: DocumentItem[];
}

export interface ChatStreamRequest {
  question: string;
  document_ids?: string[] | null;
}

export interface SourceCitation {
  chunk_id: string;
  document_id: string;
  file_name: string;
  section_title: string;
  page_number: number;
  excerpt: string;
  score: number;
  cosine_similarity: number;
}

export interface SSETokenPayload {
  text: string;
}

export interface SSESourcesPayload {
  grounded: boolean;
  sources: SourceCitation[];
}

export interface SSEErrorPayload {
  code: string;
  message: string;
}

export interface SSEDonePayload {
  latency_ms: number;
  ttft_ms: number;
  model: string;
}

// Persistência local (localStorage) na V1
export interface QueryHistoryEntry {
  id: string;
  question: string;
  answer_markdown: string;
  grounded: boolean;
  sources: SourceCitation[];
  pinned: boolean;
  created_at: string;
}
```
