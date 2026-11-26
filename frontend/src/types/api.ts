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
  progress_percent?: number | null;
  stage_detail?: string | null;
  processed_items?: number | null;
  total_items?: number | null;
  last_activity_at?: string | null;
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

export interface QueryHistoryEntry {
  id: string;
  question: string;
  answer_markdown: string;
  grounded: boolean;
  sources: SourceCitation[];
  pinned: boolean;
  created_at: string;
  document_ids?: string[] | null;
  ttft_ms?: number;
  latency_ms?: number;
}
