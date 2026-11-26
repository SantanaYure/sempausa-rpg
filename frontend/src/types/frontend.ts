import type { ProcessingStage, SourceCitation } from "@/types/api";

export type StreamStatus =
  | "idle"
  | "connecting"
  | "streaming"
  | "done"
  | "aborted"
  | "error";

export interface StoredWorkspace {
  id: string;
  name: string;
  created_at: string;
}

export interface UiPreferences {
  selected_document_ids: string[] | null;
  history_drawer_open_desktop: boolean;
}

export interface ParsedRagSections {
  tldr: string;
  details: string;
  sourcesMarkdown: string;
  fallbackRaw: string | null;
}

export interface ActiveAnswerState {
  status: StreamStatus;
  question: string;
  markdown: string;
  grounded: boolean | null;
  sources: SourceCitation[];
  errorMessage: string | null;
  fromHistory: boolean;
  historyEntryId: string | null;
  ttftMs: number | null;
  latencyMs: number | null;
  model: string | null;
}

export interface DocumentStageMap {
  [documentId: string]: ProcessingStage;
}

export interface DocumentProgressInfo {
  stage: ProcessingStage;
  progressPercent: number;
  stageDetail: string;
  processedItems: number | null;
  totalItems: number | null;
  lastActivityAt: string | null;
}

export interface DocumentProgressMap {
  [documentId: string]: DocumentProgressInfo;
}
