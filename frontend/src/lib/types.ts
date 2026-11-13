export type Campaign = {
  id: string;
  name: string;
  owner_id: string;
  system_name: string | null;
  edition: string | null;
  system_confirmed_at: string | null;
  created_at: string;
  role?: "gm" | "player";
};

export type DocumentStatus =
  | "processing"
  | "awaiting_system_confirmation"
  | "indexing"
  | "ready"
  | "failed";

export type RuleDocument = {
  id: string;
  campaign_id: string;
  file_name: string;
  file_extension: "pdf" | "doc" | "docx";
  status: DocumentStatus;
  detected_system: string | null;
  detected_edition: string | null;
  detection_confidence: number | null;
  page_count: number | null;
  processing_ms: number | null;
  indexing_ms: number | null;
  warning_message: string | null;
  error_message: string | null;
  created_at: string;
};

export type Citation = {
  document_id: string;
  file_name: string;
  page_number: number;
  chunk_id: string;
};

export type SearchResult = {
  history_id: string | null;
  answer: string;
  is_not_found: boolean;
  citation_validation_failed: boolean;
  citations: Citation[];
  latency_ms: number;
};

export type SearchHistoryEntry = {
  id: string;
  campaign_id: string;
  user_id: string;
  question: string;
  answer: string;
  is_not_found: boolean;
  citation_validation_failed: boolean;
  citations: Citation[];
  generation_model: string;
  latency_ms: number;
  created_at: string;
};
