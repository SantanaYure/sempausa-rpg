import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useToast } from "@/app/ToastContext";
import { ApiError } from "@/services/apiClient";
import {
  deleteDocument as deleteDocumentApi,
  getDocumentStatus,
  listDocuments,
  uploadDocument as uploadDocumentApi,
} from "@/services/documentService";
import { createWorkspace } from "@/services/workspaceService";
import { loadWorkspace, saveWorkspace } from "@/storage/localStorage";
import type { DocumentItem } from "@/types/api";
import type {
  DocumentProgressMap,
  DocumentStageMap,
  StoredWorkspace,
} from "@/types/frontend";
import { validateUploadFile } from "@/utils/fileValidation";
import { PROCESSING_STAGE_META } from "@/utils/formatters";

interface WorkspaceContextValue {
  workspace: StoredWorkspace | null;
  documents: DocumentItem[];
  readyDocuments: DocumentItem[];
  processingCount: number;
  stages: DocumentStageMap;
  progressMap: DocumentProgressMap;
  highlightedDocId: string | null;
  isBootstrapping: boolean;
  backendOffline: boolean;
  isUploading: boolean;
  refreshDocuments: () => Promise<void>;
  uploadFiles: (files: File[]) => Promise<void>;
  removeDocument: (documentId: string) => Promise<void>;
  recoverWorkspace: () => Promise<StoredWorkspace | null>;
}

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

let bootstrapSingleton: Promise<StoredWorkspace> | null = null;

async function ensureWorkspaceExists(): Promise<StoredWorkspace> {
  const existing = loadWorkspace();
  if (existing?.id) return existing;

  if (!bootstrapSingleton) {
    bootstrapSingleton = createWorkspace("Minha Mesa")
      .then((created) => {
        const stored: StoredWorkspace = {
          id: created.id,
          name: created.name,
          created_at: created.created_at,
        };
        saveWorkspace(stored);
        return stored;
      })
      .finally(() => {
        bootstrapSingleton = null;
      });
  }

  return bootstrapSingleton;
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const { pushToast } = useToast();
  const [workspace, setWorkspace] = useState<StoredWorkspace | null>(() =>
    loadWorkspace(),
  );
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [stages, setStages] = useState<DocumentStageMap>({});
  const [progressMap, setProgressMap] = useState<DocumentProgressMap>({});
  const [highlightedDocId, setHighlightedDocId] = useState<string | null>(null);
  const [isBootstrapping, setIsBootstrapping] = useState(true);
  const [backendOffline, setBackendOffline] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const workspaceRef = useRef<StoredWorkspace | null>(workspace);
  workspaceRef.current = workspace;

  const recoverWorkspace = useCallback(async (): Promise<StoredWorkspace | null> => {
    try {
      const created = await createWorkspace("Minha Mesa");
      const stored: StoredWorkspace = {
        id: created.id,
        name: created.name,
        created_at: created.created_at,
      };
      saveWorkspace(stored);
      setWorkspace(stored);
      setDocuments([]);
      setStages({});
      setProgressMap({});
      setBackendOffline(false);
      pushToast(
        "Sua sessão anterior expirou por inatividade. Uma nova mesa foi criada — reenvie seus livros para novas consultas.",
        "warning",
      );
      return stored;
    } catch {
      setBackendOffline(true);
      return null;
    }
  }, [pushToast]);

  const refreshDocuments = useCallback(async () => {
    const active = workspaceRef.current;
    if (!active) return;

    try {
      const response = await listDocuments(active.id);
      setDocuments(response.documents);
      setBackendOffline(false);
    } catch (error) {
      if (error instanceof ApiError && error.isWorkspaceNotFound) {
        await recoverWorkspace();
        return;
      }
      setBackendOffline(true);
    }
  }, [recoverWorkspace]);

  useEffect(() => {
    let active = true;

    async function bootstrap() {
      try {
        const ws = await ensureWorkspaceExists();
        if (!active) return;
        setWorkspace(ws);
        workspaceRef.current = ws;

        try {
          const response = await listDocuments(ws.id);
          if (!active) return;
          setDocuments(response.documents);
          setBackendOffline(false);
        } catch (error) {
          if (!active) return;
          if (error instanceof ApiError && error.isWorkspaceNotFound) {
            await recoverWorkspace();
          } else {
            setBackendOffline(true);
          }
        }
      } catch {
        if (!active) return;
        setBackendOffline(true);
      } finally {
        if (active) setIsBootstrapping(false);
      }
    }

    void bootstrap();
    return () => {
      active = false;
    };
  }, [recoverWorkspace]);

  // Polling de 1.5s para documentos pending/processing com pausa em aba oculta
  const pendingIdsKey = useMemo(
    () =>
      documents
        .filter((doc) => doc.status === "pending" || doc.status === "processing")
        .map((doc) => doc.id)
        .join(","),
    [documents],
  );

  useEffect(() => {
    if (!workspace?.id || !pendingIdsKey) return;

    const pendingIds = pendingIdsKey.split(",");
    let timerId: number | null = null;
    let cancelled = false;
    const controller = new AbortController();

    const pollOnce = async () => {
      if (cancelled || document.visibilityState === "hidden") return;

      const results = await Promise.allSettled(
        pendingIds.map((docId) =>
          getDocumentStatus(workspace.id, docId, controller.signal),
        ),
      );

      if (cancelled) return;

      const updates = new Map<
        string,
        Awaited<ReturnType<typeof getDocumentStatus>>
      >();
      let workspaceExpired = false;
      for (const res of results) {
        if (res.status === "fulfilled") {
          updates.set(res.value.id, res.value);
        } else if (
          res.reason instanceof ApiError &&
          res.reason.isWorkspaceNotFound
        ) {
          workspaceExpired = true;
        }
      }

      if (workspaceExpired) {
        await recoverWorkspace();
        return;
      }

      if (updates.size === 0) return;

      setStages((prev) => {
        const next = { ...prev };
        updates.forEach((statusItem, id) => {
          next[id] = statusItem.stage;
        });
        return next;
      });

      setProgressMap((prev) => {
        const next = { ...prev };
        updates.forEach((statusItem, id) => {
          const fallback = PROCESSING_STAGE_META[statusItem.stage];
          next[id] = {
            stage: statusItem.stage,
            progressPercent: statusItem.progress_percent ?? fallback.progress,
            stageDetail: statusItem.stage_detail || fallback.label,
            processedItems: statusItem.processed_items ?? null,
            totalItems: statusItem.total_items ?? null,
            lastActivityAt: statusItem.last_activity_at ?? statusItem.updated_at,
          };
        });
        return next;
      });

      setDocuments((prev) =>
        prev.map((doc) => {
          const nextStatus = updates.get(doc.id);
          if (!nextStatus) return doc;

          if (doc.status !== "ready" && nextStatus.status === "ready") {
            pushToast(`"${doc.file_name}" pronto para consulta!`, "success");
          } else if (doc.status !== "error" && nextStatus.status === "error") {
            pushToast(
              nextStatus.error_message ||
                `Erro ao processar "${doc.file_name}".`,
              "error",
            );
          }

          return {
            ...doc,
            status: nextStatus.status,
            page_count: nextStatus.page_count,
            chunk_count: nextStatus.chunk_count,
            error_code: nextStatus.error_code,
            error_message: nextStatus.error_message,
            updated_at: nextStatus.updated_at,
          };
        }),
      );
    };

    const schedule = () => {
      timerId = window.setInterval(() => {
        void pollOnce();
      }, 1500);
    };

    const handleVisibility = () => {
      if (document.visibilityState === "visible") {
        void pollOnce();
      }
    };

    void pollOnce();
    schedule();
    document.addEventListener("visibilitychange", handleVisibility);

    return () => {
      cancelled = true;
      controller.abort();
      if (timerId !== null) window.clearInterval(timerId);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [workspace?.id, pendingIdsKey, pushToast, recoverWorkspace]);

  const uploadFiles = useCallback(
    async (files: File[]) => {
      if (files.length === 0) return;

      let activeWs = workspaceRef.current;
      if (!activeWs) {
        activeWs = await recoverWorkspace();
        if (!activeWs) {
          pushToast(
            "Não foi possível conectar ao servidor. Verifique se o backend está ativo.",
            "error",
          );
          return;
        }
      }

      setIsUploading(true);
      try {
        for (const file of files) {
          const check = validateUploadFile(file);
          if (!check.valid) {
            pushToast(check.error || "Arquivo inválido.", "error");
            continue;
          }

          try {
            const created = await uploadDocumentApi(activeWs.id, file);
            setBackendOffline(false);
            setStages((prev) => ({ ...prev, [created.id]: "queued" }));
            setProgressMap((prev) => ({
              ...prev,
              [created.id]: {
                stage: "queued",
                progressPercent: 5,
                stageDetail: "Na fila aguardando início do processamento...",
                processedItems: null,
                totalItems: null,
                lastActivityAt: created.updated_at,
              },
            }));
            setDocuments((prev) => [
              created,
              ...prev.filter((d) => d.id !== created.id),
            ]);
          } catch (error) {
            if (error instanceof ApiError) {
              if (error.isWorkspaceNotFound) {
                const recovered = await recoverWorkspace();
                if (recovered) {
                  activeWs = recovered;
                }
                break;
              }
              if (error.code === "DUPLICATE_DOCUMENT") {
                pushToast(
                  `Este arquivo já está na sua biblioteca ("${file.name}").`,
                  "warning",
                );
                const existingId =
                  typeof error.details?.document_id === "string"
                    ? error.details.document_id
                    : null;
                if (existingId) {
                  setHighlightedDocId(existingId);
                  window.setTimeout(() => setHighlightedDocId(null), 1800);
                }
                continue;
              }
              pushToast(error.message, "error");
            } else {
              setBackendOffline(true);
              pushToast(
                "Falha de conexão ao enviar arquivo. Verifique o servidor da API.",
                "error",
              );
            }
          }
        }
      } finally {
        setIsUploading(false);
      }
    },
    [pushToast, recoverWorkspace],
  );

  const removeDocument = useCallback(
    async (documentId: string) => {
      const activeWs = workspaceRef.current;
      if (!activeWs) return;

      try {
        await deleteDocumentApi(activeWs.id, documentId);
        setDocuments((prev) => prev.filter((doc) => doc.id !== documentId));
        setProgressMap((prev) => {
          const next = { ...prev };
          delete next[documentId];
          return next;
        });
        pushToast("Documento removido da mesa.", "info");
      } catch (error) {
        if (error instanceof ApiError && error.isWorkspaceNotFound) {
          await recoverWorkspace();
          return;
        }
        pushToast(
          error instanceof Error
            ? error.message
            : "Não foi possível remover o documento.",
          "error",
        );
      }
    },
    [pushToast, recoverWorkspace],
  );

  const readyDocuments = useMemo(
    () => documents.filter((doc) => doc.status === "ready"),
    [documents],
  );

  const processingCount = useMemo(
    () =>
      documents.filter(
        (doc) => doc.status === "pending" || doc.status === "processing",
      ).length,
    [documents],
  );

  const value = useMemo<WorkspaceContextValue>(
    () => ({
      workspace,
      documents,
      readyDocuments,
      processingCount,
      stages,
      progressMap,
      highlightedDocId,
      isBootstrapping,
      backendOffline,
      isUploading,
      refreshDocuments,
      uploadFiles,
      removeDocument,
      recoverWorkspace,
    }),
    [
      workspace,
      documents,
      readyDocuments,
      processingCount,
      stages,
      progressMap,
      highlightedDocId,
      isBootstrapping,
      backendOffline,
      isUploading,
      refreshDocuments,
      uploadFiles,
      removeDocument,
      recoverWorkspace,
    ],
  );

  return (
    <WorkspaceContext.Provider value={value}>
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace(): WorkspaceContextValue {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) {
    throw new Error("useWorkspace deve ser usado dentro de WorkspaceProvider.");
  }
  return ctx;
}
