import { useEffect, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  Loader2,
  RefreshCw,
  Trash2,
  Upload,
} from "lucide-react";
import { useNavigate } from "react-router";
import { useWorkspace } from "@/app/WorkspaceContext";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import type { DocumentItem } from "@/types/api";
import { ACCEPTED_FILE_INPUT_ATTR } from "@/utils/fileValidation";
import {
  formatElapsedDuration,
  formatFileSize,
  PROCESSING_STAGE_META,
} from "@/utils/formatters";

export function LibraryPage() {
  const navigate = useNavigate();
  const {
    documents,
    readyDocuments,
    processingCount,
    stages,
    progressMap,
    highlightedDocId,
    isBootstrapping,
    backendOffline,
    isUploading,
    uploadFiles,
    removeDocument,
    refreshDocuments,
  } = useWorkspace();

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    if (!confirmDeleteId) return;
    const timeoutId = window.setTimeout(() => {
      setConfirmDeleteId(null);
    }, 5000);
    return () => window.clearTimeout(timeoutId);
  }, [confirmDeleteId]);

  useEffect(() => {
    if (processingCount === 0) return;
    setNowMs(Date.now());
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [processingCount]);

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const files = event.target.files ? Array.from(event.target.files) : [];
    event.target.value = "";
    if (files.length > 0) {
      void uploadFiles(files);
    }
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    const files = Array.from(event.dataTransfer.files);
    if (files.length > 0) {
      void uploadFiles(files);
    }
  };

  const renderDocumentCard = (doc: DocumentItem) => {
    const stage = stages[doc.id] ?? (doc.status === "pending" ? "queued" : "extracting");
    const stageMeta = PROCESSING_STAGE_META[stage];
    const progressInfo = progressMap[doc.id];
    const progressPercent = progressInfo?.progressPercent ?? stageMeta.progress;
    const stageDetail = progressInfo?.stageDetail ?? stageMeta.label;
    const lastActivityIso = progressInfo?.lastActivityAt ?? doc.updated_at;
    const elapsedSeconds = Math.max(
      0,
      Math.floor((nowMs - new Date(doc.created_at).getTime()) / 1000),
    );
    const idleSeconds = Math.max(
      0,
      Math.floor((nowMs - new Date(lastActivityIso).getTime()) / 1000),
    );
    const isRateLimited = stageDetail.toLowerCase().includes("limite temporário");
    const isPossiblyStalled = idleSeconds >= 60 && !isRateLimited;
    const isLargeOrLong =
      elapsedSeconds >= 15 ||
      (doc.page_count !== null && doc.page_count >= 40) ||
      doc.chunk_count >= 60;
    const isHighlighted = highlightedDocId === doc.id;
    const isConfirmingDelete = confirmDeleteId === doc.id;

    return (
      <article
        key={doc.id}
        className={`rounded-xl px-4 py-5 transition-colors ${
          isHighlighted
            ? "bg-orange-500/10"
            : doc.status === "error"
              ? "bg-error-bg/40"
              : "hover:bg-ink-primary/4"
        }`}
      >
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex min-w-0 items-start gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-[var(--radius-md)] bg-surface-2 font-[var(--font-mono)] text-[11px] font-medium uppercase text-lilac-300">
              {doc.file_ext}
            </span>

            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="truncate text-sm font-semibold text-ink-primary sm:text-base">
                  {doc.file_name}
                </h3>

                {doc.status === "ready" && (
                  <Badge variant="ready">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Pronto
                  </Badge>
                )}

                {(doc.status === "pending" || doc.status === "processing") && (
                  <Badge variant="lilac">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Processando
                  </Badge>
                )}

                {doc.status === "error" && (
                  <Badge variant="error">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    Erro
                  </Badge>
                )}
              </div>

              <p className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-ink-muted">
                <span>{formatFileSize(doc.file_size_bytes)}</span>
                {doc.page_count !== null && <span>{doc.page_count} páginas</span>}
                {doc.chunk_count > 0 && <span>{doc.chunk_count} trechos</span>}
              </p>

              {(doc.status === "pending" || doc.status === "processing") && (
                <div className="mt-3 max-w-xl">
                  <div className="mb-1.5 flex items-start justify-between gap-3 text-xs">
                    <span
                      className={`leading-snug ${
                        isRateLimited || isPossiblyStalled
                          ? "text-orange-300"
                          : "text-lilac-300"
                      }`}
                    >
                      {stageDetail}
                    </span>
                    <span className="shrink-0 font-[var(--font-mono)] text-ink-muted">
                      {progressPercent}%
                    </span>
                  </div>

                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-3">
                    <div
                      className={`h-full rounded-full transition-all duration-300 ${
                        isRateLimited || isPossiblyStalled
                          ? "bg-gradient-to-r from-orange-500 to-orange-400 animate-pulse"
                          : "bg-gradient-to-r from-lilac-500 to-lilac-400 animate-pulse"
                      }`}
                      style={{ width: `${progressPercent}%` }}
                    />
                  </div>

                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-ink-muted">
                    <span className="inline-flex items-center gap-1 font-[var(--font-mono)]">
                      <Clock className="h-3 w-3 text-ink-muted" />
                      {formatElapsedDuration(elapsedSeconds)}
                    </span>

                    <span className="inline-flex items-center gap-1.5">
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${
                          isPossiblyStalled
                            ? "bg-orange-400"
                            : isRateLimited
                              ? "bg-orange-400 animate-ping"
                              : "bg-lilac-400 animate-pulse"
                        }`}
                      />
                      {idleSeconds < 8
                        ? "Ativo agora"
                        : `Última atividade há ${formatElapsedDuration(idleSeconds)}`}
                    </span>
                  </div>

                  {isPossiblyStalled ? (
                    <p className="mt-2 rounded-[var(--radius-sm)] bg-orange-500/5 px-2.5 py-1.5 text-[11px] leading-relaxed text-orange-300">
                      Esta etapa está demorando mais que o normal (sem atualização há{" "}
                      {formatElapsedDuration(idleSeconds)}). Arquivos muito grandes podem
                      pausar brevemente; se continuar parado, você pode remover e reenviar.
                    </p>
                  ) : isRateLimited ? (
                    <p className="mt-2 rounded-[var(--radius-sm)] bg-orange-500/5 px-2.5 py-1.5 text-[11px] leading-relaxed text-orange-300">
                      A indexação será retomada automaticamente após a pausa da API.
                    </p>
                  ) : isLargeOrLong ? (
                    <p className="mt-1.5 text-[11px] leading-relaxed text-ink-secondary">
                      Livros extensos podem levar alguns minutos.
                    </p>
                  ) : null}
                </div>
              )}

              {doc.status === "error" && (
                <p className="mt-2 rounded-[var(--radius-sm)] bg-error-bg px-3 py-2 text-xs leading-relaxed text-error">
                  {doc.error_message ||
                    "Não foi possível processar este documento. Tente enviar outro arquivo."}
                </p>
              )}
            </div>
          </div>

          <div className="flex shrink-0 items-center justify-end gap-1.5">
            {isConfirmingDelete ? (
              <>
                <Button
                  variant="danger-ghost"
                  size="sm"
                  onClick={() => {
                    setConfirmDeleteId(null);
                    void removeDocument(doc.id);
                  }}
                >
                  Confirmar
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setConfirmDeleteId(null)}
                >
                  Cancelar
                </Button>
              </>
            ) : (
              <Button
                variant="danger-ghost"
                size="sm"
                aria-label={`Remover ${doc.file_name}`}
                onClick={() => setConfirmDeleteId(doc.id)}
              >
                <Trash2 className="h-4 w-4" />
                <span className="sm:hidden">Remover</span>
              </Button>
            )}
          </div>
        </div>
      </article>
    );
  };

  return (
    <div className="mx-auto flex w-full max-w-4xl flex-1 flex-col gap-6">
      <section className="flex flex-col justify-between gap-4 pb-2 sm:flex-row sm:items-end">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight text-ink-primary sm:text-4xl">
            Biblioteca da Sessão
          </h1>
          <p className="mt-1 text-sm text-ink-secondary">
            Reúna os livros de regras que você usa na mesa.
          </p>
        </div>

        <div className="flex flex-col items-stretch gap-1.5 sm:items-end">
          <Button
            variant="primary"
            size="lg"
            disabled={readyDocuments.length === 0}
            onClick={() => navigate("/consulta")}
            className="w-full sm:w-auto"
          >
            <span>Ir para a Mesa</span>
            <ArrowRight className="h-4 w-4" />
          </Button>
          {readyDocuments.length === 0 && (
            <span className="text-center text-xs text-ink-muted sm:text-right">
              Disponível após a indexação do primeiro livro
            </span>
          )}
        </div>
      </section>

      {backendOffline && (
        <div className="flex flex-col items-start justify-between gap-3 rounded-[var(--radius-md)] bg-surface-2 px-4 py-3 text-sm sm:flex-row sm:items-center">
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-orange-400" />
            <p className="text-ink-primary">
              API indisponível no momento. Inicie o backend FastAPI em{" "}
              <code className="font-[var(--font-mono)] text-xs text-orange-300">
                http://127.0.0.1:8001
              </code>{" "}
              para enviar e indexar livros.
            </p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void refreshDocuments()}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Reconectar
          </Button>
        </div>
      )}

      <section
        onDragOver={(event) => {
          event.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        className={`group flex flex-col items-center justify-center rounded-[var(--radius-xl)] border px-6 py-10 sm:py-12 text-center transition-all duration-150 ${
          isDragging
            ? "border-dashed border-lilac-400 bg-lilac-950/60"
            : "border-glass-edge bg-ink-primary/4"
        }`}
      >
        <input
          ref={fileInputRef}
          type="file"
          multiple
          accept={ACCEPTED_FILE_INPUT_ATTR}
          onChange={handleFileChange}
          className="hidden"
        />

        <span className="glass-surface flex h-14 w-14 items-center justify-center rounded-2xl text-lilac-200">
          {isUploading ? (
            <Loader2 className="h-6 w-6 animate-spin" />
          ) : (
            <Upload className="h-6 w-6" />
          )}
        </span>

        <h2 className="mt-4 text-base font-semibold text-ink-primary sm:text-lg">
          {isDragging
            ? "Solte para adicionar à mesa"
            : "Arraste seus livros para cá"}
        </h2>
        <p className="mt-2 text-sm text-ink-muted">
          PDF com texto, DOCX, HTML, MD ou TXT, até 50 MB por arquivo
        </p>

        <Button
          variant="secondary"
          size="md"
          disabled={isUploading}
          onClick={() => fileInputRef.current?.click()}
          className="mt-5"
        >
          {isUploading ? "Enviando..." : "Selecionar arquivos"}
        </Button>
      </section>

      {isBootstrapping ? (
        <div className="flex items-center justify-center gap-2 py-10 text-sm text-ink-muted">
          <Loader2 className="h-4 w-4 animate-spin text-lilac-400" />
          Carregando biblioteca da mesa...
        </div>
      ) : documents.length > 0 ? (
        <section className="flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-ink-primary">
              Seus livros <span className="ml-1 text-sm font-normal text-ink-muted">{documents.length}</span>
            </h2>
          </div>
          <div className="divide-y divide-border-subtle rounded-2xl bg-surface-1">
            {documents.map(renderDocumentCard)}
          </div>
        </section>
      ) : (
        <p className="text-center text-sm text-ink-muted">
          Após a indexação, você poderá consultar as regras e conferir a página de cada resposta.
        </p>
      )}
    </div>
  );
}
