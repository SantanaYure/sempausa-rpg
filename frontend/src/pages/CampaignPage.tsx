import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type FormEvent,
} from "react";
import {
  AlertCircle,
  ArrowUpRight,
  BookMarked,
  Check,
  CheckCircle2,
  ChevronRight,
  Clock3,
  Copy,
  FileText,
  History,
  Link2,
  LoaderCircle,
  MessageCircle,
  Plus,
  RefreshCw,
  Send,
  ShieldAlert,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  UploadCloud,
  Users,
  X,
} from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { useAuth } from "../context/useAuth";
import { apiRequest } from "../lib/api";
import type { Campaign, RuleDocument, SearchResult } from "../lib/types";
import { CONSENT_VERSION, STATUS_LABEL } from "../lib/constants";
import { supabase } from "../lib/supabase";

type Invite = { invite_id: string; token: string; expires_at: string };
type ActiveInvite = { invite_id: string; expires_at: string };

export function CampaignPage() {
  const { campaignId = "" } = useParams();
  const { user } = useAuth();
  const [campaign, setCampaign] = useState<Campaign | null>(null);
  const [role, setRole] = useState<"gm" | "player" | null>(null);
  const [documents, setDocuments] = useState<RuleDocument[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [consentAccepted, setConsentAccepted] = useState(false);
  const [hasConsent, setHasConsent] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [systemDrafts, setSystemDrafts] = useState<
    Record<string, { system: string; edition: string }>
  >({});
  const [confirmingId, setConfirmingId] = useState("");
  const [invite, setInvite] = useState<Invite | null>(null);
  const [activeInvite, setActiveInvite] = useState<ActiveInvite | null>(null);
  const [inviteBusy, setInviteBusy] = useState(false);
  const [inviteCopied, setInviteCopied] = useState(false);
  const [question, setQuestion] = useState("");
  const [searching, setSearching] = useState(false);
  const [answer, setAnswer] = useState<SearchResult | null>(null);
  const [openingCitation, setOpeningCitation] = useState("");
  const [feedback, setFeedback] = useState<boolean | null>(null);

  const loadDocuments = useCallback(async () => {
    try {
      const docs = await apiRequest<RuleDocument[]>(
        `/api/campaigns/${campaignId}/documents`,
      );
      setDocuments(docs);
      setSystemDrafts((previous) => {
        const next = { ...previous };
        for (const doc of docs) {
          if (doc.status === "awaiting_system_confirmation" && !next[doc.id]) {
            next[doc.id] = {
              system: doc.detected_system ?? "",
              edition: doc.detected_edition ?? "",
            };
          }
        }
        return next;
      });
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Não foi possível carregar os documentos.",
      );
    }
  }, [campaignId]);

  useEffect(() => {
    let active = true;
    async function initialize() {
      if (!supabase || !user) return;
      setLoading(true);
      const [campaignResult, memberResult, consentResult] = await Promise.all([
        supabase
          .from("campaigns")
          .select("*")
          .eq("id", campaignId)
          .maybeSingle(),
        supabase
          .from("campaign_members")
          .select("role")
          .eq("campaign_id", campaignId)
          .eq("user_id", user.id)
          .maybeSingle(),
        supabase
          .from("ai_data_consents")
          .select("consent_version")
          .eq("user_id", user.id)
          .eq("consent_version", CONSENT_VERSION)
          .maybeSingle(),
      ]);
      if (!active) return;
      if (campaignResult.error || memberResult.error)
        setError(
          campaignResult.error?.message ??
            memberResult.error?.message ??
            "Não foi possível abrir esta mesa.",
        );
      if (!campaignResult.data)
        setError("Mesa não encontrada ou você não faz parte dela.");
      setCampaign(campaignResult.data as Campaign | null);
      setRole((memberResult.data?.role as "gm" | "player" | undefined) ?? null);
      setHasConsent(Boolean(consentResult.data));
      setLoading(false);
      if (campaignResult.data && memberResult.data) void loadDocuments();
    }
    void initialize();
    return () => {
      active = false;
    };
  }, [campaignId, loadDocuments, user]);

  useEffect(() => {
    if (!campaign || !role) return;
    const timer = window.setInterval(() => {
      void loadDocuments();
    }, 3500);
    return () => window.clearInterval(timer);
  }, [campaign, role, loadDocuments]);

  useEffect(() => {
    if (role !== "gm") return;
    let alive = true;
    apiRequest<ActiveInvite | null>(
      `/api/campaigns/${campaignId}/invites/active`,
    )
      .then((active) => {
        if (alive) setActiveInvite(active);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [campaignId, role]);

  const readyCount = useMemo(
    () => documents.filter((document) => document.status === "ready").length,
    [documents],
  );
  const isGM = role === "gm";

  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    setUploading(true);
    setError("");
    try {
      if (!hasConsent) {
        if (!consentAccepted || !supabase || !user)
          throw new Error(
            "Leia e aceite o aviso do Gemini gratuito para continuar.",
          );
        const consent = await supabase
          .from("ai_data_consents")
          .insert({ user_id: user.id, consent_version: CONSENT_VERSION });
        if (consent.error && consent.error.code !== "23505")
          throw new Error(consent.error.message);
        setHasConsent(true);
      }
      const body = new FormData();
      body.append("file", file);
      await apiRequest(`/api/campaigns/${campaignId}/documents`, {
        method: "POST",
        body,
      });
      setFile(null);
      const input = document.getElementById(
        "book-file",
      ) as HTMLInputElement | null;
      if (input) input.value = "";
      await loadDocuments();
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Não foi possível enviar o arquivo.",
      );
    } finally {
      setUploading(false);
    }
  }

  async function confirmSystem(documentId: string) {
    const details = systemDrafts[documentId];
    if (!details?.system.trim() || !details.edition.trim()) return;
    setConfirmingId(documentId);
    setError("");
    try {
      await apiRequest(`/api/documents/${documentId}/confirm-system`, {
        method: "POST",
        body: JSON.stringify({
          system_name: details.system.trim(),
          edition: details.edition.trim(),
        }),
      });
      await loadDocuments();
      if (supabase) {
        const updated = await supabase
          .from("campaigns")
          .select("*")
          .eq("id", campaignId)
          .maybeSingle();
        if (updated.data) setCampaign(updated.data as Campaign);
      }
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Não foi possível confirmar o sistema.",
      );
    } finally {
      setConfirmingId("");
    }
  }

  async function retryDocument(documentId: string) {
    try {
      await apiRequest(`/api/documents/${documentId}/retry`, {
        method: "POST",
      });
      await loadDocuments();
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Não foi possível tentar novamente.",
      );
    }
  }

  async function removeDocument(documentId: string) {
    if (
      !window.confirm("Remover este arquivo e seus trechos indexados da mesa?")
    )
      return;
    try {
      await apiRequest(`/api/documents/${documentId}`, { method: "DELETE" });
      await loadDocuments();
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Não foi possível remover o arquivo.",
      );
    }
  }

  async function createInvite() {
    setInviteBusy(true);
    setError("");
    try {
      const created = await apiRequest<Invite>(
        `/api/campaigns/${campaignId}/invites`,
        { method: "POST" },
      );
      setInvite(created);
      setActiveInvite({
        invite_id: created.invite_id,
        expires_at: created.expires_at,
      });
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Não foi possível criar o convite.",
      );
    } finally {
      setInviteBusy(false);
    }
  }

  async function copyInvite() {
    if (!invite) return;
    await navigator.clipboard.writeText(
      `${window.location.origin}/join?token=${encodeURIComponent(invite.token)}`,
    );
    setInviteCopied(true);
    window.setTimeout(() => setInviteCopied(false), 1800);
  }

  async function revokeInvite() {
    const inviteId = invite?.invite_id ?? activeInvite?.invite_id;
    if (!inviteId) return;
    try {
      await apiRequest(`/api/campaigns/${campaignId}/invites/${inviteId}`, {
        method: "DELETE",
      });
      setInvite(null);
      setActiveInvite(null);
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Não foi possível revogar o convite.",
      );
    }
  }

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!question.trim()) return;
    setSearching(true);
    setError("");
    setAnswer(null);
    setFeedback(null);
    try {
      if (!hasConsent) {
        if (!consentAccepted || !supabase || !user)
          throw new Error(
            "Leia e aceite o aviso do Gemini gratuito para continuar.",
          );
        const consent = await supabase
          .from("ai_data_consents")
          .insert({ user_id: user.id, consent_version: CONSENT_VERSION });
        if (consent.error && consent.error.code !== "23505")
          throw new Error(consent.error.message);
        setHasConsent(true);
      }
      const result = await apiRequest<SearchResult>(
        `/api/campaigns/${campaignId}/search`,
        {
          method: "POST",
          body: JSON.stringify({ question: question.trim() }),
        },
      );
      setAnswer(result);
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Não foi possível consultar as regras.",
      );
    } finally {
      setSearching(false);
    }
  }

  async function openCitation(documentId: string, page: number) {
    const popup = window.open("about:blank", "_blank");
    if (popup) popup.opener = null;
    setOpeningCitation(`${documentId}:${page}`);
    try {
      const result = await apiRequest<{ url: string }>(
        `/api/documents/${documentId}/source-url?page=${page}`,
      );
      if (popup) popup.location.href = result.url;
      else window.location.href = result.url;
    } catch (reason) {
      popup?.close();
      setError(
        reason instanceof Error
          ? reason.message
          : "Não foi possível abrir a fonte.",
      );
    } finally {
      setOpeningCitation("");
    }
  }

  async function sendFeedback(helpful: boolean) {
    if (!answer?.history_id) return;
    try {
      await apiRequest(`/api/history/${answer.history_id}/feedback`, {
        method: "POST",
        body: JSON.stringify({ helpful }),
      });
      setFeedback(helpful);
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Não foi possível registrar a avaliação.",
      );
    }
  }

  if (loading)
    return (
      <div className="page-shell">
        <div className="loading-card">
          <span className="spinner" /> Abrindo sua mesa…
        </div>
      </div>
    );
  if (!campaign)
    return (
      <div className="page-shell">
        <div className="notice notice-error">
          {error || "Mesa não encontrada."}
        </div>
      </div>
    );

  return (
    <div className="page-shell">
      <header className="page-topline campaign-topline">
        <div>
          <span className="eyebrow">Biblioteca da mesa</span>
          <h1>{campaign.name}</h1>
          <p className="topline-subtitle">
            {campaign.system_name ? (
              <>
                {campaign.system_name}
                {campaign.edition ? ` · ${campaign.edition}` : ""}
              </>
            ) : (
              "Defina o sistema ao confirmar o primeiro livro."
            )}
          </p>
        </div>
        <div className="topline-actions">
          <Link
            className="button button-quiet"
            to={`/app/campaigns/${campaignId}/history`}
          >
            <History size={17} /> Histórico
          </Link>
          {isGM && (
            <button
              className="button button-secondary"
              onClick={() => void createInvite()}
              disabled={inviteBusy}
            >
              <Users size={17} /> {inviteBusy ? "Criando…" : "Convidar"}
            </button>
          )}
        </div>
      </header>
      {error && (
        <div className="notice notice-error" role="alert">
          <AlertCircle size={18} />
          <span>{error}</span>
          <button
            className="notice-dismiss"
            onClick={() => setError("")}
            aria-label="Fechar aviso"
          >
            <X size={16} />
          </button>
        </div>
      )}

      <section className="query-panel" aria-labelledby="query-title">
        <div className="query-heading">
          <span className="query-icon">
            <Sparkles size={18} />
          </span>
          <div>
            <span className="eyebrow light">Consulta rápida</span>
            <h2 id="query-title">Qual regra está em jogo?</h2>
          </div>
          <span className="query-time">
            <Clock3 size={14} /> alvo p95 ≤ 5s
          </span>
        </div>
        <form className="question-form" onSubmit={ask}>
          <label className="sr-only" htmlFor="rules-question">
            Pergunte sobre as regras desta mesa
          </label>
          <textarea
            id="rules-question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            maxLength={1000}
            rows={2}
            placeholder="Ex.: Como funciona um ataque de oportunidade?"
            disabled={!readyCount || searching}
          />
          <button
            className="button button-primary ask-button"
            type="submit"
            disabled={!readyCount || searching || question.trim().length < 2}
          >
            {searching ? (
              <>
                <LoaderCircle className="spin" size={17} /> Consultando
              </>
            ) : (
              <>
                <Send size={16} /> Consultar
              </>
            )}
          </button>
        </form>
        {!hasConsent && (
          <label className="consent-check query-consent">
            <input
              type="checkbox"
              checked={consentAccepted}
              onChange={(event) => setConsentAccepted(event.target.checked)}
            />
            <span>
              Antes de consultar: no nível gratuito, suas perguntas e trechos
              dos livros enviados ao Gemini podem ser usados pelo Google para
              melhorar produtos e passar por revisão humana. Envie somente
              materiais que sua mesa pode compartilhar. Este aceite é necessário
              para consultar e enviar arquivos.
            </span>
          </label>
        )}
        <div className="query-footnote">
          <span>
            {readyCount
              ? `${readyCount} ${readyCount === 1 ? "livro pronto" : "livros prontos"} para consulta`
              : "Envie e prepare um livro para começar"}
          </span>
          <span>As respostas citam documento e página</span>
        </div>
      </section>

      {answer && (
        <section
          className={`answer-card ${answer.is_not_found ? "answer-empty" : ""}`}
          aria-live="polite"
        >
          <div className="answer-label">
            <span className="answer-dot" />
            {answer.is_not_found
              ? "Não encontrei nos materiais"
              : "Resposta baseada na biblioteca"}
            <span className="answer-latency">
              {(answer.latency_ms / 1000).toFixed(1)}s
            </span>
          </div>
          <p className="answer-text">{answer.answer}</p>
          {answer.citations.length > 0 && (
            <div className="citation-list">
              <span className="citation-label">Fontes consultadas</span>
              {answer.citations.map((citation) => (
                <button
                  className="citation-chip"
                  key={citation.chunk_id}
                  onClick={() =>
                    void openCitation(
                      citation.document_id,
                      citation.page_number,
                    )
                  }
                  disabled={
                    openingCitation ===
                    `${citation.document_id}:${citation.page_number}`
                  }
                >
                  <FileText size={14} />
                  <span>{citation.file_name}</span>
                  <b>p. {citation.page_number}</b>
                  <ArrowUpRight size={13} />
                </button>
              ))}
            </div>
          )}
          {answer.history_id && (
            <div className="answer-feedback">
              <span>Esta resposta ajudou?</span>
              <button
                onClick={() => void sendFeedback(true)}
                className={feedback === true ? "selected" : ""}
                aria-label="Sim, ajudou"
                title="Ajudou"
              >
                <ThumbsUp size={15} />
              </button>
              <button
                onClick={() => void sendFeedback(false)}
                className={feedback === false ? "selected" : ""}
                aria-label="Não ajudou"
                title="Não ajudou"
              >
                <ThumbsDown size={15} />
              </button>
            </div>
          )}
        </section>
      )}

      <div className="library-layout">
        <section className="library-main">
          <div className="section-heading">
            <div>
              <h2>Livros da mesa</h2>
              <p>PDF, DOC ou DOCX · até 50 MiB por arquivo</p>
            </div>
            <span className="count-pill">{documents.length} arquivos</span>
          </div>
          {isGM && (
            <form className="upload-card" onSubmit={handleUpload}>
              <div className="upload-icon">
                <UploadCloud size={21} />
              </div>
              <div className="upload-copy">
                <strong>Adicione um livro de regras</strong>
                <span>
                  PDF com texto selecionável ou documento Word. DOC e DOCX viram
                  PDF para citar a página.
                </span>
              </div>
              <label
                className="button button-secondary file-picker"
                htmlFor="book-file"
              >
                {file ? "Trocar arquivo" : "Escolher arquivo"}
                <input
                  id="book-file"
                  type="file"
                  accept=".pdf,.doc,.docx,application/pdf,application/msword,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                  onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                />
              </label>
              {file && (
                <div className="selected-file">
                  <FileText size={15} />
                  <span>{file.name}</span>
                  <button
                    type="button"
                    onClick={() => {
                      setFile(null);
                      const input = document.getElementById(
                        "book-file",
                      ) as HTMLInputElement | null;
                      if (input) input.value = "";
                    }}
                    aria-label="Remover seleção"
                  >
                    <X size={14} />
                  </button>
                </div>
              )}
              <div className="upload-actions">
                <span className="upload-disclaimer">
                  {!hasConsent && (
                    <>
                      <ShieldAlert size={14} /> Aceite o aviso acima antes de
                      enviar.
                    </>
                  )}
                </span>
                <button
                  className="button button-primary"
                  type="submit"
                  disabled={
                    !file || uploading || (!hasConsent && !consentAccepted)
                  }
                >
                  {uploading ? (
                    <>
                      <LoaderCircle className="spin" size={16} /> Enviando…
                    </>
                  ) : (
                    <>
                      <Plus size={16} /> Enviar livro
                    </>
                  )}
                </button>
              </div>
            </form>
          )}

          {documents.length ? (
            <div className="document-list">
              {documents.map((document) => (
                <article className="document-card" key={document.id}>
                  <div className={`document-icon status-${document.status}`}>
                    <FileText size={19} />
                  </div>
                  <div className="document-info">
                    <div className="document-title-row">
                      <h3 title={document.file_name}>{document.file_name}</h3>
                      <span className={`status-pill status-${document.status}`}>
                        {document.status === "ready" ? (
                          <CheckCircle2 size={13} />
                        ) : document.status === "failed" ? (
                          <AlertCircle size={13} />
                        ) : (
                          <LoaderCircle
                            className={
                              document.status === "processing" ||
                              document.status === "indexing"
                                ? "spin"
                                : ""
                            }
                            size={13}
                          />
                        )}
                        {STATUS_LABEL[document.status]}
                      </span>
                    </div>
                    <p>
                      {document.status === "ready"
                        ? `${document.page_count ?? "—"} páginas · preparo ${document.processing_ms === null ? "—" : `${(document.processing_ms / 1000).toFixed(1)}s`} · indexação ${document.indexing_ms === null ? "—" : `${(document.indexing_ms / 1000).toFixed(1)}s`}`
                        : document.status === "awaiting_system_confirmation"
                          ? "Confira a identificação sugerida antes de indexar."
                          : (document.error_message ??
                            document.warning_message ??
                            "Preparando o conteúdo para consulta…")}
                    </p>
                    {document.warning_message &&
                      document.status !== "ready" && (
                        <div className="document-warning">
                          <AlertCircle size={14} /> {document.warning_message}
                        </div>
                      )}
                    {document.status === "awaiting_system_confirmation" && (
                      <div className="system-confirm-box">
                        <div className="system-confirm-heading">
                          <strong>Confirme o sistema e a edição</strong>
                          {document.detection_confidence !== null && (
                            <span>
                              confiança{" "}
                              {Math.round(document.detection_confidence * 100)}%
                            </span>
                          )}
                        </div>
                        <div className="system-fields">
                          <label>
                            <span>Sistema</span>
                            <input
                              value={systemDrafts[document.id]?.system ?? ""}
                              onChange={(event) =>
                                setSystemDrafts((old) => ({
                                  ...old,
                                  [document.id]: {
                                    ...(old[document.id] ?? {
                                      system: "",
                                      edition: "",
                                    }),
                                    system: event.target.value,
                                  },
                                }))
                              }
                              placeholder="Ex.: Dungeons & Dragons"
                            />
                          </label>
                          <label>
                            <span>Edição</span>
                            <input
                              value={systemDrafts[document.id]?.edition ?? ""}
                              onChange={(event) =>
                                setSystemDrafts((old) => ({
                                  ...old,
                                  [document.id]: {
                                    ...(old[document.id] ?? {
                                      system: "",
                                      edition: "",
                                    }),
                                    edition: event.target.value,
                                  },
                                }))
                              }
                              placeholder="Ex.: 5ª edição (2014)"
                            />
                          </label>
                          <button
                            className="button button-primary"
                            onClick={() => void confirmSystem(document.id)}
                            disabled={
                              confirmingId === document.id ||
                              !systemDrafts[document.id]?.system.trim() ||
                              !systemDrafts[document.id]?.edition.trim()
                            }
                          >
                            {confirmingId === document.id ? (
                              "Confirmando…"
                            ) : (
                              <>
                                <Check size={15} /> Confirmar
                              </>
                            )}
                          </button>
                        </div>
                        {campaign.system_name && (
                          <small>
                            Esta mesa já usa {campaign.system_name}
                            {campaign.edition ? ` · ${campaign.edition}` : ""}.
                            Outro sistema ou edição precisa de uma mesa
                            separada.
                          </small>
                        )}
                      </div>
                    )}
                  </div>
                  {isGM && (
                    <div className="document-actions">
                      {document.status === "failed" && (
                        <button
                          className="icon-button"
                          onClick={() => void retryDocument(document.id)}
                          title="Tentar novamente"
                          aria-label={`Tentar ${document.file_name} novamente`}
                        >
                          <RefreshCw size={16} />
                        </button>
                      )}
                      <button
                        className="icon-button danger"
                        onClick={() => void removeDocument(document.id)}
                        title="Remover arquivo"
                        aria-label={`Remover ${document.file_name}`}
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  )}
                </article>
              ))}
            </div>
          ) : (
            !isGM && (
              <div className="empty-card compact-empty">
                <div className="empty-icon">
                  <BookMarked size={20} />
                </div>
                <h3>A mesa ainda não tem livros</h3>
                <p>Peça ao mestre para enviar o material de regras.</p>
              </div>
            )
          )}
          {documents.some(
            (document) =>
              document.status === "failed" &&
              /escane|imagem|texto extraível/i.test(
                document.error_message ?? "",
              ),
          ) && (
            <div className="scan-note">
              <AlertCircle size={16} />
              <span>
                PDFs escaneados sem texto selecionável não são aceitos neste
                piloto. A extração por OCR ainda não está disponível.
              </span>
            </div>
          )}
        </section>

        <aside className="library-aside">
          <div className="aside-card system-card">
            <span className="aside-icon">
              <BookMarked size={18} />
            </span>
            <span className="eyebrow">Sistema da mesa</span>
            <h3>{campaign.system_name ?? "Aguardando identificação"}</h3>
            <p>
              {campaign.edition ??
                "A edição será definida ao confirmar o primeiro livro."}
            </p>
            <div className="aside-rule" />
            <span className="aside-small">
              Uma mesa usa um sistema e edição. Assim, a busca não mistura
              regras diferentes.
            </span>
          </div>
          <div className="aside-card invite-card">
            <span className="aside-icon">
              <Users size={18} />
            </span>
            <span className="eyebrow">Mesa compartilhada</span>
            <h3>Convide seus jogadores</h3>
            <p>
              O link exige login e expira em 7 dias. Você pode revogá-lo quando
              quiser.
            </p>
            {isGM ? (
              invite ? (
                <div className="invite-result">
                  <span className="invite-link-preview">
                    <Link2 size={14} /> Convite protegido · login obrigatório
                  </span>
                  <div className="invite-buttons">
                    <button
                      className="button button-secondary"
                      onClick={() => void copyInvite()}
                    >
                      {inviteCopied ? <Check size={15} /> : <Copy size={15} />}
                      {inviteCopied ? "Copiado" : "Copiar link"}
                    </button>
                    <button
                      className="button button-quiet danger-text"
                      onClick={() => void revokeInvite()}
                    >
                      Revogar
                    </button>
                  </div>
                  <small>
                    Expira em{" "}
                    {new Date(invite.expires_at).toLocaleDateString("pt-BR")}
                  </small>
                </div>
              ) : activeInvite ? (
                <div className="invite-result">
                  <span className="invite-link-preview">
                    <Link2 size={14} /> Há um link ativo para esta mesa.
                  </span>
                  <div className="invite-buttons">
                    <button
                      className="button button-secondary"
                      onClick={() => void createInvite()}
                      disabled={inviteBusy}
                    >
                      <Plus size={14} /> Gerar novo
                    </button>
                    <button
                      className="button button-quiet danger-text"
                      onClick={() => void revokeInvite()}
                    >
                      Revogar
                    </button>
                  </div>
                  <small>
                    Token não pode ser recuperado após sair. Expira em{" "}
                    {new Date(activeInvite.expires_at).toLocaleDateString(
                      "pt-BR",
                    )}
                    .
                  </small>
                </div>
              ) : (
                <button
                  className="button button-secondary full-width"
                  onClick={() => void createInvite()}
                  disabled={inviteBusy}
                >
                  <Plus size={15} /> Gerar convite
                </button>
              )
            ) : (
              <span className="member-note">
                <Users size={14} /> Você participa como jogador.
              </span>
            )}
          </div>
          <Link
            className="history-link-card"
            to={`/app/campaigns/${campaignId}/history`}
          >
            <span className="history-link-icon">
              <History size={19} />
            </span>
            <span>
              <strong>Seu histórico</strong>
              <small>Privado para você</small>
            </span>
            <ChevronRight size={17} />
          </Link>
          <div className="aside-tip">
            <MessageCircle size={16} />
            <p>
              Não encontrou uma resposta? Confira se o livro está pronto e se a
              pergunta pertence a esta edição.
            </p>
          </div>
        </aside>
      </div>
    </div>
  );
}
