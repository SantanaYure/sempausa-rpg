import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import {
  AlertTriangle,
  ArrowLeft,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Clock,
  Copy,
  History,
  Loader2,
  Pin,
  Search,
  Send,
  Square,
  Trash2,
  X,
} from "lucide-react";
import { useNavigate } from "react-router";
import { useToast } from "@/app/ToastContext";
import { useWorkspace } from "@/app/WorkspaceContext";
import { MarkdownContent } from "@/components/consulta/MarkdownContent";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { useChatStream } from "@/hooks/useChatStream";
import { useQueryHistory } from "@/hooks/useQueryHistory";
import {
  loadUiPreferences,
  saveUiPreferences,
} from "@/storage/localStorage";
import type { QueryHistoryEntry } from "@/types/api";
import { formatRelativeTime } from "@/utils/formatters";
import { parseRagSections } from "@/utils/parseRagSections";

const QUICK_SUGGESTIONS = [
  "Como funciona agarrar?",
  "Qual o dano de queda?",
  "Como funciona ataque de oportunidade?",
];

export function ConsultaPage() {
  const navigate = useNavigate();
  const { pushToast } = useToast();
  const { workspace, readyDocuments, processingCount, recoverWorkspace } =
    useWorkspace();

  const {
    entries,
    pinnedEntries,
    recentEntries,
    searchQuery,
    setSearchQuery,
    addEntry,
    togglePin,
    deleteEntry,
    clearUnpinned,
  } = useQueryHistory();

  const { answer, submitQuestion, stop, openHistoryEntry } = useChatStream({
    workspaceId: workspace?.id ?? null,
    onWorkspaceExpired: recoverWorkspace,
    onComplete: addEntry,
  });

  const [question, setQuestion] = useState("");
  const [selectedDocIds, setSelectedDocIds] = useState<string[] | null>(
    () => loadUiPreferences().selected_document_ids,
  );
  const [expandedSourceIds, setExpandedSourceIds] = useState<
    Record<string, boolean>
  >({});
  const [copied, setCopied] = useState(false);
  const [mobileHistoryOpen, setMobileHistoryOpen] = useState(false);
  const [confirmClearHistory, setConfirmClearHistory] = useState(false);

  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  // Foco automático ao abrir /consulta no desktop (Spec 06 — 3.3.B)
  useEffect(() => {
    if (readyDocuments.length > 0 && window.innerWidth >= 1024) {
      textareaRef.current?.focus();
    }
  }, [readyDocuments.length]);

  // Auto-expansão do textarea entre 1 e 4 linhas (Spec 06 — 3.3.B)
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 108)}px`;
  }, [question]);

  const validSelectedDocIds = useMemo(() => {
    if (!selectedDocIds) return null;
    const readyIds = new Set(readyDocuments.map((d) => d.id));
    const filtered = selectedDocIds.filter((id) => readyIds.has(id));
    return filtered.length > 0 && filtered.length < readyDocuments.length
      ? filtered
      : null;
  }, [selectedDocIds, readyDocuments]);

  useEffect(() => {
    const prefs = loadUiPreferences();
    saveUiPreferences({
      ...prefs,
      selected_document_ids: validSelectedDocIds,
    });
  }, [validSelectedDocIds]);

  const isBusy =
    answer.status === "connecting" || answer.status === "streaming";

  // Atalhos de teclado: "/", "Ctrl+K" / "Cmd+K", "Esc"
  useEffect(() => {
    const handleKeyDown = (event: globalThis.KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const isInputFocused =
        target?.tagName === "INPUT" ||
        target?.tagName === "TEXTAREA" ||
        target?.isContentEditable;

      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        textareaRef.current?.focus();
        textareaRef.current?.select();
        return;
      }

      if (event.key === "/" && !isInputFocused) {
        event.preventDefault();
        textareaRef.current?.focus();
        return;
      }

      if (event.key === "Escape") {
        if (mobileHistoryOpen) {
          setMobileHistoryOpen(false);
        } else if (isBusy) {
          stop();
        } else if (document.activeElement === textareaRef.current) {
          textareaRef.current?.blur();
        }
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isBusy, mobileHistoryOpen, stop]);

  const sections = useMemo(
    () => parseRagSections(answer.markdown),
    [answer.markdown],
  );

  const activeHistoryEntry = useMemo(
    () => entries.find((item) => item.id === answer.historyEntryId) ?? null,
    [entries, answer.historyEntryId],
  );

  const handleSubmit = (event?: FormEvent) => {
    event?.preventDefault();
    if (isBusy || question.trim().length < 2 || readyDocuments.length === 0) {
      return;
    }
    setExpandedSourceIds({});
    void submitQuestion(question, validSelectedDocIds);
  };

  const handleTextareaKeyDown = (
    event: KeyboardEvent<HTMLTextAreaElement>,
  ) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      handleSubmit();
    }
  };

  const handleRemoveBookFilter = (docId: string) => {
    setSelectedDocIds((prev) => {
      if (!prev) return null;
      const readyIds = new Set(readyDocuments.map((doc) => doc.id));
      const next = prev.filter((id) => id !== docId && readyIds.has(id));
      return next.length > 0 ? next : null;
    });
  };

  const handleBookFilterChange = (value: string) => {
    if (value === "__all_books__") {
      setSelectedDocIds(null);
      return;
    }
    if (!value) return;

    setSelectedDocIds((prev) => {
      if (prev === null) return [value];
      const readyIds = new Set(readyDocuments.map((doc) => doc.id));
      const next = prev.filter((id) => readyIds.has(id));
      if (!next.includes(value)) next.push(value);
      return next.length >= readyDocuments.length ? null : next;
    });
  };

  const selectedReadyDocuments = useMemo(() => {
    if (!validSelectedDocIds) return [];
    const selectedIds = new Set(validSelectedDocIds);
    return readyDocuments.filter((doc) => selectedIds.has(doc.id));
  }, [readyDocuments, validSelectedDocIds]);

  const handleCopyAnswer = async () => {
    if (!answer.markdown) return;
    try {
      await navigator.clipboard.writeText(answer.markdown);
      setCopied(true);
      pushToast("Resposta copiada em Markdown.", "success");
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      pushToast("Não foi possível copiar para a área de transferência.", "error");
    }
  };

  const handleSelectHistory = (entry: QueryHistoryEntry) => {
    setExpandedSourceIds({});
    openHistoryEntry(entry);
    setMobileHistoryOpen(false);
  };

  const renderHistoryItem = (entry: QueryHistoryEntry) => {
    const isSelected = answer.historyEntryId === entry.id;
    return (
      <div
        key={entry.id}
        className={`group flex items-start justify-between gap-2 rounded-[var(--radius-md)] p-2.5 transition-colors ${
          isSelected
            ? "bg-lilac-400/10"
            : "hover:bg-ink-primary/5"
        }`}
      >
        <button
          type="button"
          onClick={() => handleSelectHistory(entry)}
          className="min-w-0 flex-1 text-left"
        >
          <p className="line-clamp-2 text-xs font-medium leading-snug text-ink-primary">
            {entry.question}
          </p>
          <div className="mt-1.5 flex items-center gap-2 font-[var(--font-mono)] text-[11px] text-ink-muted">
            {entry.sources[0] && (
              <span className="text-orange-300">
                Pág. {entry.sources[0].page_number}
              </span>
            )}
            <span>{formatRelativeTime(entry.created_at)}</span>
          </div>
        </button>

        <div className="flex shrink-0 items-center gap-0.5 opacity-80 sm:opacity-0 sm:transition-opacity sm:group-hover:opacity-100 sm:group-focus-within:opacity-100">
          <button
            type="button"
            onClick={() => togglePin(entry.id)}
            aria-label={entry.pinned ? "Desafixar regra" : "Fixar regra"}
            className={`rounded p-1.5 transition-colors hover:bg-surface-3 ${
              entry.pinned ? "text-orange-400" : "text-ink-muted hover:text-orange-300"
            }`}
          >
            <Pin className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => deleteEntry(entry.id)}
            aria-label="Excluir do histórico"
            className="rounded p-1.5 text-ink-muted transition-colors hover:bg-error-bg hover:text-error"
          >
            <Trash2 className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    );
  };

  const historyPanelContent = (
    <div className="flex h-full flex-col gap-3">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <History className="h-4 w-4 text-lilac-400" />
          <h2 className="text-base font-semibold text-ink-primary">
            Histórico da Mesa
          </h2>
        </div>
        {mobileHistoryOpen && (
          <button
            type="button"
            onClick={() => setMobileHistoryOpen(false)}
            aria-label="Fechar histórico"
            className="rounded p-1 text-ink-muted hover:bg-surface-2 hover:text-ink-primary lg:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      <div className="relative">
        <Search className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
        <input
          type="search"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Buscar no histórico..."
          className="h-9 w-full rounded-[var(--radius-sm)] border border-border-subtle bg-surface-2 pr-3 pl-8 text-xs text-ink-primary placeholder:text-ink-muted"
        />
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto pr-0.5">
        {pinnedEntries.length > 0 && (
          <section className="space-y-2">
            <h3 className="flex items-center gap-1.5 text-xs font-medium text-orange-300">
              <Pin className="h-3 w-3" />
              Fixadas ({pinnedEntries.length})
            </h3>
            <div className="space-y-1.5">
              {pinnedEntries.map(renderHistoryItem)}
            </div>
          </section>
        )}

        {recentEntries.length > 0 && (
          <section className="space-y-2">
            <h3 className="flex items-center gap-1.5 text-xs font-medium text-ink-muted">
              <Clock className="h-3 w-3" />
              Recentes ({recentEntries.length})
            </h3>
            <div className="space-y-1.5">
              {recentEntries.map(renderHistoryItem)}
            </div>
          </section>
        )}

        {pinnedEntries.length === 0 && recentEntries.length === 0 && (
          <p className="px-1 py-3 text-sm text-ink-muted">
            {searchQuery.trim()
              ? "Nenhuma consulta encontrada no histórico."
              : "Suas consultas ficam salvas aqui."}
          </p>
        )}
      </div>

      {entries.some((item) => !item.pinned) && (
        <div className="border-t border-border-subtle pt-3">
          {confirmClearHistory ? (
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs text-ink-secondary">
                Limpar não fixadas?
              </span>
              <div className="flex gap-1">
                <Button
                  variant="danger-ghost"
                  size="sm"
                  onClick={() => {
                    clearUnpinned();
                    setConfirmClearHistory(false);
                  }}
                >
                  Sim
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setConfirmClearHistory(false)}
                >
                  Não
                </Button>
              </div>
            </div>
          ) : (
            <Button
              variant="ghost"
              size="sm"
              className="w-full"
              onClick={() => setConfirmClearHistory(true)}
            >
              <Trash2 className="h-3.5 w-3.5" />
              Limpar não fixadas
            </Button>
          )}
        </div>
      )}
    </div>
  );

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-1 gap-8">
      {/* Sidebar Desktop */}
      <aside className="hidden w-60 shrink-0 flex-col self-start border-r border-border-subtle pr-5 lg:sticky lg:top-24 lg:flex lg:max-h-[calc(100dvh-7rem)]">
        {historyPanelContent}
      </aside>

      {/* Drawer Mobile */}
      {mobileHistoryOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/70 backdrop-blur-xs"
            onClick={() => setMobileHistoryOpen(false)}
          />
          <aside className="glass-surface relative z-10 flex h-full w-80 max-w-[85vw] flex-col p-4 shadow-[var(--shadow-card)]">
            {historyPanelContent}
          </aside>
        </div>
      )}

      {/* Área Principal de Consulta */}
      <div className="flex min-w-0 flex-1 flex-col gap-4">
        <div className="flex items-center justify-between lg:hidden">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setMobileHistoryOpen(true)}
          >
            <History className="h-4 w-4" />
            Histórico ({entries.length})
          </Button>
          <Button variant="ghost" size="sm" onClick={() => navigate("/")}>
            <ArrowLeft className="h-4 w-4" />
            Biblioteca
          </Button>
        </div>

        {/* Guard de Biblioteca Vazia */}
        {readyDocuments.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-[var(--radius-xl)] bg-surface-1 px-6 py-12 text-center">
            {processingCount > 0 ? (
              <>
                <Loader2 className="h-8 w-8 animate-spin text-lilac-400" />
                <h1 className="mt-4 text-lg font-bold text-ink-primary">
                  Seus livros estão sendo indexados...
                </h1>
                <p className="mt-1 max-w-md text-sm text-ink-secondary">
                  A consulta será liberada automaticamente assim que o primeiro
                  livro concluir a indexação.
                </p>
              </>
            ) : (
              <>
                <span className="flex h-12 w-12 items-center justify-center rounded-full bg-lilac-400/10 text-lilac-300">
                  <BookOpen className="h-6 w-6" />
                </span>
                <h1 className="mt-4 text-lg font-bold text-ink-primary">
                  Nenhum livro pronto nesta mesa
                </h1>
                <p className="mt-1 max-w-md text-sm text-ink-secondary">
                  Adicione um livro à Biblioteca para consultar suas regras.
                </p>
                <Button
                  variant="primary"
                  size="lg"
                  className="mt-5"
                  onClick={() => navigate("/")}
                >
                  Ir para a Biblioteca
                </Button>
              </>
            )}
          </div>
        ) : (
          <>
            <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">Mesa de consulta</h1>
            {/* Composer de Pergunta */}
            <form
              onSubmit={handleSubmit}
              className="glass-surface rounded-3xl p-3"
            >
              <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
                <div className="relative flex-1">
                  <textarea
                    ref={textareaRef}
                    rows={1}
                    maxLength={1000}
                    value={question}
                    onChange={(e) => setQuestion(e.target.value)}
                    onKeyDown={handleTextareaKeyDown}
                    aria-label="Pergunta sobre uma regra"
                    placeholder="Qual regra você quer consultar?"
                    className="max-h-[108px] min-h-[40px] w-full resize-none overflow-y-auto rounded-xl bg-transparent px-2 py-1.5 text-sm text-ink-primary placeholder:text-ink-muted sm:text-base"
                  />
                </div>

                <div className="flex items-center justify-end gap-2">
                  <span className="hidden px-1.5 py-0.5 font-[var(--font-mono)] text-[11px] text-ink-muted sm:inline-block">
                    / ou Ctrl+K
                  </span>

                  {isBusy ? (
                    <Button
                      type="button"
                      variant="danger-ghost"
                      size="md"
                      onClick={stop}
                    >
                      <Square className="h-4 w-4 fill-current" />
                      Parar
                    </Button>
                  ) : (
                    <Button
                      type="submit"
                      variant="primary"
                      size="md"
                      disabled={question.trim().length < 2}
                    >
                      <Send className="h-4 w-4" />
                      Perguntar
                    </Button>
                  )}
                </div>
              </div>
            </form>

            {/* Filtro de Livros */}
            <div className="flex min-w-0 flex-col gap-2 sm:flex-row sm:items-center">
              <div className="flex min-w-0 items-center gap-3">
                <label
                  htmlFor="document-filter-select"
                  className="shrink-0 font-[var(--font-mono)] text-xs text-ink-muted"
                >
                  Livros:
                </label>
                <div className="relative min-w-0 flex-1 sm:flex-none">
                  <select
                    id="document-filter-select"
                    value={validSelectedDocIds === null ? "__all_books__" : ""}
                    onChange={(event) =>
                      handleBookFilterChange(event.currentTarget.value)
                    }
                    className="h-11 w-full appearance-none rounded-xl border border-border-subtle bg-surface-2 px-3 pr-10 text-sm text-ink-primary transition-colors hover:border-border-strong focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-lilac-400 sm:w-80"
                  >
                    {validSelectedDocIds === null ? (
                      <option value="__all_books__">
                        Todos os livros ({readyDocuments.length})
                      </option>
                    ) : (
                      <option value="" disabled>
                        Adicionar outro livro...
                      </option>
                    )}
                    {validSelectedDocIds !== null && (
                      <option value="__all_books__">
                        Todos os livros ({readyDocuments.length})
                      </option>
                    )}
                    {readyDocuments
                      .filter(
                        (doc) => !validSelectedDocIds?.includes(doc.id),
                      )
                      .map((doc) => (
                        <option key={doc.id} value={doc.id}>
                          {doc.file_name}
                        </option>
                      ))}
                  </select>
                  <ChevronDown className="pointer-events-none absolute top-1/2 right-3 h-4 w-4 -translate-y-1/2 text-ink-muted" />
                </div>
              </div>

              {selectedReadyDocuments.length > 0 && (
                <div
                  role="group"
                  aria-label="Livros selecionados para a busca"
                  className="flex min-w-0 flex-wrap gap-2 sm:flex-1 sm:pl-1"
                >
                  {selectedReadyDocuments.map((doc) => (
                    <span
                      key={doc.id}
                      title={doc.file_name}
                      className="inline-flex min-h-9 max-w-full items-center gap-1.5 rounded-full bg-lilac-400/10 py-1 pl-3 pr-1 text-xs text-lilac-200"
                    >
                      <span className="max-w-[220px] truncate">
                        {doc.file_name}
                      </span>
                      <button
                        type="button"
                        aria-label={`Remover ${doc.file_name} do filtro`}
                        onClick={() => handleRemoveBookFilter(doc.id)}
                        className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-lilac-200 transition-colors hover:bg-lilac-400/15 hover:text-ink-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-lilac-400"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </span>
                  ))}
                </div>
              )}
            </div>
          </>
        )}

        {/* Área de Resposta */}
        <section aria-live="polite" className="flex flex-1 flex-col gap-4">
          {answer.status === "idle" && readyDocuments.length > 0 && (
            <div className="py-6">
              <h2 className="text-sm font-medium text-ink-secondary">Sugestões de consulta</h2>
              <div className="mt-3 flex flex-wrap gap-2">
                {QUICK_SUGGESTIONS.map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    onClick={() => {
                      setQuestion(suggestion);
                      textareaRef.current?.focus();
                    }}
                    className="min-h-11 rounded-full bg-surface-1 px-4 text-left text-sm text-ink-secondary transition-colors hover:bg-surface-2 hover:text-ink-primary"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          )}

          {answer.status !== "idle" && (
            <article className="min-w-0 space-y-6 rounded-3xl bg-surface-1 p-5 sm:p-8">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="break-words text-xl font-semibold tracking-tight text-ink-primary sm:text-2xl">
                  {answer.question}
                </h2>
                {answer.fromHistory && (
                  <Badge variant="lilac">Do histórico</Badge>
                )}
              </div>

              {answer.status === "connecting" && (
                <div className="py-2">
                  <div className="flex items-center gap-2.5 text-sm text-lilac-300">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Buscando trechos nos seus livros...
                  </div>
                  <div className="mt-4 space-y-2">
                    <div className="h-3 w-3/4 animate-pulse rounded bg-surface-3" />
                    <div className="h-3 w-1/2 animate-pulse rounded bg-surface-3" />
                  </div>
                </div>
              )}

              {answer.status === "error" && (
                <div className="flex flex-col items-start justify-between gap-3 rounded-[var(--radius-lg)] bg-error-bg p-4 sm:flex-row sm:items-center">
                  <div className="flex items-start gap-2.5 text-sm text-error">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                    <p>{answer.errorMessage || "Erro ao gerar resposta."}</p>
                  </div>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      void submitQuestion(answer.question, validSelectedDocIds)
                    }
                  >
                    Tentar novamente
                  </Button>
                </div>
              )}

              {(sections.tldr || sections.fallbackRaw) && (
                <section>
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                    <h3
                      className={`text-sm font-semibold ${
                        answer.grounded === false
                          ? "text-lilac-300"
                          : "text-orange-300"
                      }`}
                    >
                      {answer.grounded === false
                        ? "Não encontrado nos livros"
                        : "Resumo direto"}
                    </h3>

                    {answer.status === "done" && (
                      <div className="flex items-center gap-1">
                        {activeHistoryEntry && (
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => togglePin(activeHistoryEntry.id)}
                            className={
                              activeHistoryEntry.pinned ? "text-orange-400" : ""
                            }
                          >
                            <Pin className="h-3.5 w-3.5" />
                            {activeHistoryEntry.pinned ? "Fixada" : "Fixar"}
                          </Button>
                        )}
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => void handleCopyAnswer()}
                        >
                          {copied ? (
                            <Check className="h-3.5 w-3.5 text-ready" />
                          ) : (
                            <Copy className="h-3.5 w-3.5" />
                          )}
                          {copied ? "Copiado" : "Copiar"}
                        </Button>
                      </div>
                    )}
                  </div>

                  <div className="text-[1.03rem] font-medium leading-relaxed text-ink-primary">
                    <MarkdownContent
                      content={sections.tldr || sections.fallbackRaw || ""}
                    />
                    {answer.status === "streaming" && !sections.details && (
                      <span className="stream-caret" aria-hidden="true" />
                    )}
                  </div>

                  {answer.grounded === false && answer.status === "done" && (
                    <div className="mt-3">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => navigate("/")}
                      >
                        <BookOpen className="h-3.5 w-3.5" />
                        Revisar livros na Biblioteca
                      </Button>
                    </div>
                  )}
                </section>
              )}

              {sections.details && (
                <div className="border-t border-border-subtle pt-5">
                  <h3 className="mb-3 text-sm font-semibold text-ink-secondary">
                    Detalhes e exceções
                  </h3>
                  <MarkdownContent content={sections.details} />
                  {answer.status === "streaming" && (
                    <span className="stream-caret" aria-hidden="true" />
                  )}
                </div>
              )}

              {answer.sources.length > 0 ? (
                <div className="space-y-2">
                  <h3 className="text-sm font-semibold text-ink-secondary">
                    Fontes citadas <span className="ml-1 font-normal text-ink-muted">{answer.sources.length}</span>
                  </h3>
                  <div className="space-y-2">
                    {answer.sources.map((src) => {
                      const isExpanded = Boolean(expandedSourceIds[src.chunk_id]);
                      return (
                        <div
                          key={src.chunk_id}
                          className="border-b border-border-subtle"
                        >
                          <button
                            type="button"
                            aria-expanded={isExpanded}
                            onClick={() =>
                              setExpandedSourceIds((prev) => ({
                                ...prev,
                                [src.chunk_id]: !prev[src.chunk_id],
                              }))
                            }
                            className="flex min-h-11 w-full items-center justify-between gap-3 rounded-md px-1 py-2.5 text-left hover:bg-ink-primary/4"
                          >
                            <div className="flex min-w-0 items-center gap-2">
                              {isExpanded ? (
                                <ChevronDown className="h-4 w-4 shrink-0 text-lilac-400" />
                              ) : (
                                <ChevronRight className="h-4 w-4 shrink-0 text-ink-muted" />
                              )}
                              <span className="truncate text-sm font-medium text-ink-primary">
                                {src.file_name}
                              </span>
                              <span className="hidden truncate text-xs text-ink-muted sm:inline">
                                {src.section_title}
                              </span>
                            </div>
                            <Badge
                              variant="orange"
                              className="shrink-0 font-[var(--font-mono)]"
                            >
                              Pág. {src.page_number}
                            </Badge>
                          </button>

                          {isExpanded && (
                            <div className="px-4 pb-4">
                              <p className="mb-1.5 text-xs text-lilac-300 sm:hidden">
                                Seção: {src.section_title}
                              </p>
                              <blockquote className="whitespace-pre-wrap break-words border-l-2 border-border-strong pl-4 text-sm leading-relaxed text-ink-secondary">
                                {src.excerpt}
                              </blockquote>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              ) : (
                sections.sourcesMarkdown && (
                  <div className="border-t border-border-subtle pt-5">
                    <h3 className="mb-2 text-sm font-semibold text-ink-secondary">
                      Fontes citadas
                    </h3>
                    <MarkdownContent content={sections.sourcesMarkdown} />
                  </div>
                )
              )}

              {(answer.ttftMs !== null || answer.latencyMs !== null) && (
                <details className="text-xs text-ink-muted">
                  <summary className="w-fit cursor-pointer">Dados da consulta</summary>
                  <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
                    {answer.ttftMs !== null && <span>Primeiro trecho em {answer.ttftMs} ms</span>}
                    {answer.latencyMs !== null && <span>Total de {(answer.latencyMs / 1000).toFixed(2)} s</span>}
                    {answer.model && <span>{answer.model}</span>}
                  </div>
                </details>
              )}
            </article>
          )}
        </section>
      </div>
    </div>
  );
}
