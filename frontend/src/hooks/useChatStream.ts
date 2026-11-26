import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/services/apiClient";
import { streamChatQuestion } from "@/services/chatStreamService";
import type { QueryHistoryEntry, SourceCitation } from "@/types/api";
import type { ActiveAnswerState } from "@/types/frontend";

const INITIAL_ANSWER_STATE: ActiveAnswerState = {
  status: "idle",
  question: "",
  markdown: "",
  grounded: null,
  sources: [],
  errorMessage: null,
  fromHistory: false,
  historyEntryId: null,
  ttftMs: null,
  latencyMs: null,
  model: null,
};

interface UseChatStreamOptions {
  workspaceId: string | null;
  onWorkspaceExpired: () => Promise<unknown>;
  onComplete: (entry: {
    question: string;
    answer_markdown: string;
    grounded: boolean;
    sources: SourceCitation[];
    document_ids: string[] | null;
    ttft_ms?: number;
    latency_ms?: number;
  }) => QueryHistoryEntry;
}

export function useChatStream({
  workspaceId,
  onWorkspaceExpired,
  onComplete,
}: UseChatStreamOptions) {
  const [answer, setAnswer] = useState<ActiveAnswerState>(INITIAL_ANSWER_STATE);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const stop = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setAnswer((prev) =>
      prev.status === "connecting" || prev.status === "streaming"
        ? { ...prev, status: "aborted" }
        : prev,
    );
  }, []);

  const openHistoryEntry = useCallback((entry: QueryHistoryEntry) => {
    abortRef.current?.abort();
    abortRef.current = null;
    setAnswer({
      status: "done",
      question: entry.question,
      markdown: entry.answer_markdown,
      grounded: entry.grounded,
      sources: entry.sources,
      errorMessage: null,
      fromHistory: true,
      historyEntryId: entry.id,
      ttftMs: entry.ttft_ms ?? null,
      latencyMs: entry.latency_ms ?? null,
      model: null,
    });
  }, []);

  const submitQuestion = useCallback(
    async (question: string, documentIds: string[] | null) => {
      const cleaned = question.trim();
      if (cleaned.length < 2 || !workspaceId) return;

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setAnswer({
        ...INITIAL_ANSWER_STATE,
        status: "connecting",
        question: cleaned,
      });

      let fullMarkdown = "";
      let resolvedGrounded = true;
      let resolvedSources: SourceCitation[] = [];
      let receivedStreamError = false;
      let receivedDone = false;

      try {
        await streamChatQuestion(
          workspaceId,
          { question: cleaned, document_ids: documentIds },
          {
            onToken: ({ text }) => {
              fullMarkdown += text;
              setAnswer((prev) => ({
                ...prev,
                status: "streaming",
                markdown: fullMarkdown,
              }));
            },
            onSources: ({ grounded, sources }) => {
              resolvedGrounded = grounded;
              resolvedSources = sources;
              setAnswer((prev) => ({
                ...prev,
                grounded,
                sources,
              }));
            },
            onError: ({ message }) => {
              receivedStreamError = true;
              setAnswer((prev) => ({
                ...prev,
                status: "error",
                errorMessage: message,
              }));
            },
            onDone: ({ latency_ms, ttft_ms, model }) => {
              receivedDone = true;
              if (receivedStreamError) return;
              const saved = onComplete({
                question: cleaned,
                answer_markdown: fullMarkdown,
                grounded: resolvedGrounded,
                sources: resolvedSources,
                document_ids: documentIds,
                ttft_ms,
                latency_ms,
              });
              setAnswer((prev) => ({
                ...prev,
                status: "done",
                historyEntryId: saved.id,
                ttftMs: ttft_ms,
                latencyMs: latency_ms,
                model,
              }));
            },
          },
          controller.signal,
        );

        if (
          !receivedDone &&
          !receivedStreamError &&
          !controller.signal.aborted
        ) {
          setAnswer((prev) => ({
            ...prev,
            status: "error",
            errorMessage:
              "A conexão foi encerrada antes da conclusão da resposta. Tente novamente.",
          }));
        }
      } catch (error) {
        if (controller.signal.aborted) {
          setAnswer((prev) => ({ ...prev, status: "aborted" }));
          return;
        }
        if (error instanceof ApiError && error.isWorkspaceNotFound) {
          await onWorkspaceExpired();
          setAnswer((prev) => ({
            ...prev,
            status: "error",
            errorMessage:
              "Sua sessão expirou por inatividade. Reenvie seus livros na Biblioteca.",
          }));
          return;
        }
        setAnswer((prev) => ({
          ...prev,
          status: "error",
          errorMessage:
            error instanceof Error
              ? error.message
              : "Falha ao consultar o servidor.",
        }));
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null;
        }
      }
    },
    [workspaceId, onComplete, onWorkspaceExpired],
  );

  return {
    answer,
    submitQuestion,
    stop,
    openHistoryEntry,
  };
}
