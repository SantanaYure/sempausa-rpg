import type { ApiErrorResponse } from "@/types/api";

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "/api/v1"
).replace(/\/+$/, "");

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown> | null;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }

  get isWorkspaceNotFound(): boolean {
    return this.status === 404 && this.code === "WORKSPACE_NOT_FOUND";
  }
}

export async function parseApiError(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as Partial<ApiErrorResponse>;
    if (body?.error?.code && body?.error?.message) {
      return new ApiError(
        response.status,
        body.error.code,
        body.error.message,
        body.error.details ?? null,
      );
    }
  } catch {
    // Corpo não era JSON estruturado
  }

  return new ApiError(
    response.status,
    `HTTP_${response.status}`,
    `Erro na requisição (${response.status}).`,
  );
}

interface RequestOptions extends Omit<RequestInit, "headers"> {
  workspaceId?: string;
  headers?: Record<string, string>;
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const { workspaceId, headers = {}, body, ...rest } = options;
  const mergedHeaders: Record<string, string> = { ...headers };

  if (workspaceId) {
    mergedHeaders["X-Workspace-ID"] = workspaceId;
  }

  if (body && !(body instanceof FormData) && !mergedHeaders["Content-Type"]) {
    mergedHeaders["Content-Type"] = "application/json";
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...rest,
    body,
    headers: mergedHeaders,
  });

  if (!response.ok) {
    throw await parseApiError(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}
