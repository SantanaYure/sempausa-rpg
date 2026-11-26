import { apiRequest } from "@/services/apiClient";
import type {
  DocumentItem,
  DocumentListResponse,
  DocumentStatusItem,
} from "@/types/api";

export async function listDocuments(
  workspaceId: string,
  signal?: AbortSignal,
): Promise<DocumentListResponse> {
  return apiRequest<DocumentListResponse>("/documents", {
    method: "GET",
    workspaceId,
    signal,
  });
}

export async function uploadDocument(
  workspaceId: string,
  file: File,
  signal?: AbortSignal,
): Promise<DocumentItem> {
  const formData = new FormData();
  formData.append("file", file);

  return apiRequest<DocumentItem>("/documents/upload", {
    method: "POST",
    workspaceId,
    body: formData,
    signal,
  });
}

export async function getDocumentStatus(
  workspaceId: string,
  documentId: string,
  signal?: AbortSignal,
): Promise<DocumentStatusItem> {
  return apiRequest<DocumentStatusItem>(`/documents/${documentId}/status`, {
    method: "GET",
    workspaceId,
    signal,
  });
}

export async function deleteDocument(
  workspaceId: string,
  documentId: string,
): Promise<void> {
  await apiRequest<void>(`/documents/${documentId}`, {
    method: "DELETE",
    workspaceId,
  });
}
