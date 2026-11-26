from __future__ import annotations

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
    progress_percent: int | None = None
    stage_detail: str | None = None
    processed_items: int | None = None
    total_items: int | None = None
    last_activity_at: datetime | None = None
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
