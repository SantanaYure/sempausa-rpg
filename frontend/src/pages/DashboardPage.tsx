import { useEffect, useState, type FormEvent } from "react";
import { ArrowUpRight, BookOpen, Plus, ScrollText, Users } from "lucide-react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../context/useAuth";
import { supabase } from "../lib/supabase";
import type { Campaign } from "../lib/types";

export function DashboardPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(
    searchParams.get("create") === "1",
  );
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    async function load() {
      if (!supabase || !user) return;
      setLoading(true);
      const memberships = await supabase
        .from("campaign_members")
        .select("campaign_id,role")
        .eq("user_id", user.id);
      if (memberships.error) {
        if (alive) setError(memberships.error.message);
        setLoading(false);
        return;
      }
      const ids = memberships.data.map((membership) => membership.campaign_id);
      if (!ids.length) {
        if (alive) setCampaigns([]);
        setLoading(false);
        return;
      }
      const result = await supabase
        .from("campaigns")
        .select("*")
        .in("id", ids)
        .order("created_at", { ascending: false });
      if (alive) {
        if (result.error) setError(result.error.message);
        else
          setCampaigns(
            result.data.map(
              (campaign) =>
                ({
                  ...campaign,
                  role: memberships.data.find(
                    (member) => member.campaign_id === campaign.id,
                  )?.role,
                }) as Campaign,
            ),
          );
        setLoading(false);
      }
    }
    void load();
    return () => {
      alive = false;
    };
  }, [user]);

  async function createCampaign(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!supabase || !user) return;
    setBusy(true);
    setError("");
    const result = await supabase
      .from("campaigns")
      .insert({ name: name.trim(), owner_id: user.id })
      .select("id")
      .single();
    setBusy(false);
    if (result.error) {
      setError(result.error.message);
      return;
    }
    navigate(`/app/campaigns/${result.data.id}`);
  }

  function openCreate() {
    setShowCreate(true);
    setSearchParams({ create: "1" });
  }

  return (
    <div className="page-shell">
      <header className="page-topline">
        <div>
          <span className="eyebrow">Biblioteca de regras</span>
          <h1>Suas mesas</h1>
        </div>
        <button className="button button-primary" onClick={openCreate}>
          <Plus size={17} /> Nova mesa
        </button>
      </header>
      <section className="welcome-banner">
        <div className="welcome-symbol">
          <BookOpen size={22} />
        </div>
        <div>
          <span className="eyebrow light">Sem pausa para procurar</span>
          <h2>Deixe as regras no alcance da mão.</h2>
          <p>
            Crie uma mesa, envie seus livros e consulte respostas com página e
            fonte.
          </p>
        </div>
        <div className="banner-side-note">
          <Users size={17} />
          <span>
            Convide jogadores
            <br />
            depois de criar a mesa
          </span>
        </div>
      </section>

      <div className="section-heading">
        <div>
          <h2>Mesas que você participa</h2>
          <p>Bibliotecas compartilhadas por sistema e edição.</p>
        </div>
        <span className="count-pill">
          {campaigns.length} {campaigns.length === 1 ? "mesa" : "mesas"}
        </span>
      </div>
      {error && (
        <div className="notice notice-error" role="alert">
          {error}
        </div>
      )}
      {loading ? (
        <div className="loading-card">
          <span className="spinner" /> Carregando suas mesas…
        </div>
      ) : campaigns.length ? (
        <div className="campaign-grid">
          {campaigns.map((campaign) => (
            <Link
              className="campaign-card"
              to={`/app/campaigns/${campaign.id}`}
              key={campaign.id}
            >
              <div className="campaign-card-icon">
                <ScrollText size={20} />
              </div>
              <span className="campaign-role">
                {campaign.role === "gm" ? "Mestre" : "Jogador"}
              </span>
              <h3>{campaign.name}</h3>
              <p>
                {campaign.system_name
                  ? `${campaign.system_name}${campaign.edition ? ` · ${campaign.edition}` : ""}`
                  : "Sistema ainda não definido"}
              </p>
              <span className="card-link">
                Abrir biblioteca <ArrowUpRight size={15} />
              </span>
            </Link>
          ))}
        </div>
      ) : (
        <div className="empty-card">
          <div className="empty-icon">
            <ScrollText size={23} />
          </div>
          <h3>Sua primeira mesa começa aqui</h3>
          <p>Crie uma mesa e envie o livro de regras usado na campanha.</p>
          <button className="button button-secondary" onClick={openCreate}>
            <Plus size={16} /> Criar mesa
          </button>
        </div>
      )}

      {showCreate && (
        <div
          className="modal-backdrop"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) {
              setShowCreate(false);
              setSearchParams({});
            }
          }}
        >
          <section
            className="modal-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="create-title"
          >
            <button
              className="modal-close"
              onClick={() => {
                setShowCreate(false);
                setSearchParams({});
              }}
              aria-label="Fechar"
            >
              ×
            </button>
            <span className="eyebrow">Nova biblioteca</span>
            <h2 id="create-title">Dê um nome à mesa</h2>
            <p>
              Você será o mestre e poderá enviar arquivos e convidar jogadores.
            </p>
            <form className="stack-form" onSubmit={createCampaign}>
              <label className="field-label" htmlFor="campaign-name">
                Nome da mesa
              </label>
              <input
                autoFocus
                id="campaign-name"
                required
                minLength={2}
                maxLength={80}
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="Ex.: A queda de Arton"
              />
              {error && (
                <div className="inline-error" role="alert">
                  {error}
                </div>
              )}
              <button
                className="button button-primary full-width"
                disabled={busy}
              >
                {busy ? "Criando…" : "Criar mesa"}
              </button>
            </form>
          </section>
        </div>
      )}
    </div>
  );
}
