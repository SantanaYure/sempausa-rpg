import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowUpRight,
  Clock3,
  FileText,
  History,
  Search,
  Sparkles,
} from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { apiRequest } from "../lib/api";
import type { Campaign, SearchHistoryEntry } from "../lib/types";
import { useAuth } from "../context/useAuth";
import { supabase } from "../lib/supabase";

export function HistoryPage() {
  const { campaignId = "" } = useParams();
  const { user } = useAuth();
  const [campaign, setCampaign] = useState<Campaign | null>(null);
  const [entries, setEntries] = useState<SearchHistoryEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    async function load() {
      if (!supabase || !user) return;
      const [campaignResult, historyResult] = await Promise.all([
        supabase
          .from("campaigns")
          .select("*")
          .eq("id", campaignId)
          .maybeSingle(),
        supabase
          .from("search_history")
          .select("*")
          .eq("campaign_id", campaignId)
          .eq("user_id", user.id)
          .order("created_at", { ascending: false })
          .limit(100),
      ]);
      if (!alive) return;
      if (campaignResult.error || historyResult.error)
        setError(
          campaignResult.error?.message ??
            historyResult.error?.message ??
            "Não foi possível carregar o histórico.",
        );
      setCampaign(campaignResult.data as Campaign | null);
      setEntries((historyResult.data ?? []) as SearchHistoryEntry[]);
      setLoading(false);
    }
    void load();
    return () => {
      alive = false;
    };
  }, [campaignId, user]);

  async function openCitation(documentId: string, page: number) {
    const popup = window.open("about:blank", "_blank");
    if (popup) popup.opener = null;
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
    }
  }

  return (
    <div className="page-shell">
      <header className="page-topline">
        <div>
          <Link className="back-link" to={`/app/campaigns/${campaignId}`}>
            <ArrowLeft size={15} /> Voltar à mesa
          </Link>
          <span className="eyebrow">{campaign?.name ?? "Biblioteca"}</span>
          <h1>Seu histórico</h1>
        </div>
        <span className="private-badge">
          <History size={15} /> Visível só para você
        </span>
      </header>
      <div className="history-intro">
        <div className="history-intro-icon">
          <Sparkles size={19} />
        </div>
        <div>
          <strong>Consultas da mesa, guardadas para você.</strong>
          <p>
            Respostas e perguntas não aparecem automaticamente para os outros
            membros.
          </p>
        </div>
      </div>
      {error && (
        <div className="notice notice-error" role="alert">
          {error}
        </div>
      )}
      {loading ? (
        <div className="loading-card">
          <span className="spinner" /> Carregando seu histórico…
        </div>
      ) : entries.length ? (
        <div className="history-list">
          {entries.map((entry) => (
            <article className="history-entry" key={entry.id}>
              <div className="history-entry-head">
                <span className="history-date">
                  <Clock3 size={14} />
                  {new Date(entry.created_at).toLocaleString("pt-BR", {
                    dateStyle: "medium",
                    timeStyle: "short",
                  })}
                </span>
                <span className="history-model">
                  consulta em {(entry.latency_ms / 1000).toFixed(1)}s
                </span>
              </div>
              <div className="history-question">
                <span className="question-mark">?</span>
                <div>
                  <span className="eyebrow">Você perguntou</span>
                  <p>{entry.question}</p>
                </div>
              </div>
              <div className="history-answer">
                <span className="eyebrow">
                  {entry.is_not_found
                    ? "Não encontrado nos materiais"
                    : "Resposta"}
                </span>
                <p>{entry.answer}</p>
              </div>
              {entry.citations?.length > 0 && (
                <div className="history-citations">
                  {entry.citations.map((citation) => (
                    <button
                      key={citation.chunk_id}
                      className="citation-chip"
                      onClick={() =>
                        void openCitation(
                          citation.document_id,
                          citation.page_number,
                        )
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
            </article>
          ))}
        </div>
      ) : (
        <div className="empty-card">
          <div className="empty-icon">
            <Search size={22} />
          </div>
          <h3>Nenhuma consulta por enquanto</h3>
          <p>
            Quando você pesquisar uma regra, ela ficará guardada aqui para
            revisitar.
          </p>
          <Link
            className="button button-secondary"
            to={`/app/campaigns/${campaignId}`}
          >
            Consultar regras
          </Link>
        </div>
      )}
    </div>
  );
}
