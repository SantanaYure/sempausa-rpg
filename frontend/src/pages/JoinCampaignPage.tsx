import { useEffect, useState } from "react";
import {
  ArrowRight,
  BookOpenCheck,
  CheckCircle2,
  Link2,
  ShieldCheck,
} from "lucide-react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { apiRequest } from "../lib/api";
import { useAuth } from "../context/useAuth";

export function JoinCampaignPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const token = params.get("token") ?? "";
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    async function accept() {
      if (!user || token.length < 20) return;
      setBusy(true);
      try {
        const result = await apiRequest<{ campaign_id: string }>(
          "/api/invites/accept",
          { method: "POST", body: JSON.stringify({ token }) },
        );
        if (active)
          navigate(`/app/campaigns/${result.campaign_id}`, { replace: true });
      } catch (reason) {
        if (active)
          setError(
            reason instanceof Error
              ? reason.message
              : "Não foi possível aceitar o convite.",
          );
      } finally {
        if (active) setBusy(false);
      }
    }
    void accept();
    return () => {
      active = false;
    };
  }, [navigate, token, user]);

  if (token.length < 20)
    return (
      <div className="invite-page">
        <div className="invite-card">
          <div className="brand-mark">
            <BookOpenCheck size={20} />
          </div>
          <span className="eyebrow">Convite de mesa</span>
          <h1>Este link não parece válido.</h1>
          <p>Peça ao mestre para gerar um novo convite.</p>
          <Link className="button button-primary" to="/app">
            Ir para minhas mesas <ArrowRight size={16} />
          </Link>
        </div>
      </div>
    );

  return (
    <div className="invite-page">
      <div className="invite-card">
        <div className="invite-illustration">
          <Link2 size={22} />
        </div>
        <span className="eyebrow">Você foi convidado</span>
        <h1>Entre na mesa.</h1>
        <p>
          O convite adiciona sua conta como jogador. Suas consultas continuam
          privadas.
        </p>
        <div className="invite-assurance">
          <ShieldCheck size={16} />
          <span>O link expira em 7 dias e pode ser revogado pelo mestre.</span>
        </div>
        {!user ? (
          <Link
            className="button button-primary full-width"
            to="/login"
            state={{
              from: {
                pathname: "/join",
                search: `?token=${encodeURIComponent(token)}`,
              },
            }}
          >
            Entrar ou criar conta <ArrowRight size={16} />
          </Link>
        ) : busy ? (
          <div className="loading-card">
            <span className="spinner" /> Entrando na mesa…
          </div>
        ) : error ? (
          <>
            <div className="inline-error" role="alert">
              {error}
            </div>
            <button
              className="button button-secondary full-width"
              onClick={() => window.location.reload()}
            >
              Tentar novamente
            </button>
          </>
        ) : (
          <div className="inline-success">
            <CheckCircle2 size={16} /> Convite aceito. Abrindo mesa…
          </div>
        )}
      </div>
    </div>
  );
}
