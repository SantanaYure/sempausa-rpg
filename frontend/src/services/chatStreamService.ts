import { API_BASE_URL, parseApiError } from "@/services/apiClient";
import type {
  ChatStreamRequest,
  SSEDonePayload,
  SSEErrorPayload,
  SSESourcesPayload,
  SSETokenPayload,
} from "@/types/api";

export interface ChatStreamCallbacks {
  onToken: (payload: SSETokenPayload) => void;
  onSources: (payload: SSESourcesPayload) => void;
  onError: (payload: SSEErrorPayload) => void;
  onDone: (payload: SSEDonePayload) => void;
}

function dispatchSSEBlock(
  block: string,
  callbacks: ChatStreamCallbacks,
): void {
  const lines = block.split("\n");
  let eventName = "message";
  const dataLines: string[] = [];

  for (const line of lines) {
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trimStart());
    }
  }

  if (dataLines.length === 0) return;

  const rawData = dataLines.join("\n");
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawData);
  } catch {
    return;
  }

  switch (eventName) {
    case "token":
      callbacks.onToken(parsed as SSETokenPayload);
      break;
    case "sources":
      callbacks.onSources(parsed as SSESourcesPayload);
      break;
    case "error":
      callbacks.onError(parsed as SSEErrorPayload);
      break;
    case "done":
      callbacks.onDone(parsed as SSEDonePayload);
      break;
    default:
      break;
  }
}

export async function streamChatQuestion(
  workspaceId: string,
  payload: ChatStreamRequest,
  callbacks: ChatStreamCallbacks,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/chat/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
      "X-Workspace-ID": workspaceId,
    },
    body: JSON.stringify(payload),
    signal,
  });

  if (!response.ok) {
    throw await parseApiError(response);
  }

  if (!response.body) {
    throw new Error("O navegador não retornou stream legível para a resposta.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");

      let separatorIndex = buffer.indexOf("\n\n");
      while (separatorIndex !== -1) {
        const block = buffer.slice(0, separatorIndex).trim();
        buffer = buffer.slice(separatorIndex + 2);
        if (block) {
          dispatchSSEBlock(block, callbacks);
        }
        separatorIndex = buffer.indexOf("\n\n");
      }
    }

    buffer += decoder.decode().replace(/\r\n/g, "\n");
    const trailing = buffer.trim();
    if (trailing) {
      dispatchSSEBlock(trailing, callbacks);
    }
  } finally {
    reader.releaseLock();
  }
}
