import { useEffect, useState, type FormEvent } from "react";
import { BookOpenCheck, ShieldCheck, Sparkles } from "lucide-react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/useAuth";
import { isSupabaseConfigured } from "../lib/supabase";

export function AuthPage() {
  const { session, signIn, signUp } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!session) return;
    const destination = (
      location.state as { from?: { pathname?: string; search?: string } } | null
    )?.from;
    navigate(`${destination?.pathname ?? "/app"}${destination?.search ?? ""}`, {
      replace: true,
    });
  }, [location.state, navigate, session]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    try {
      if (mode === "login") {
        await signIn(email.trim(), password);
      } else {
        await signUp(email.trim(), password);
        setMessage(
          "Conta criada. Se a confirmação por e-mail estiver ativa, abra o link enviado para entrar.",
        );
        setMode("login");
      }
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Não foi possível autenticar.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-intro">
        <div className="brand-lockup auth-brand">
          <span className="brand-mark">
            <BookOpenCheck size={20} />
          </span>
          <span className="brand-name">
            sem<span>pausa</span>
          </span>
        </div>
        <div className="auth-copy">
          <span className="eyebrow light">
            <Sparkles size={14} /> Regras à mão, jogo em movimento
          </span>
          <h1>
            Volte para a história.
            <br />
            <em>A regra fica por nossa conta.</em>
          </h1>
          <p>
            Consulte seus livros de regras com respostas objetivas e referências
            de página para conferir a fonte quando precisar.
          </p>
        </div>
        <div className="auth-footnote">
          <ShieldCheck size={16} /> Sua biblioteca pertence à mesa. Seu
          histórico é só seu.
        </div>
      </section>

      <section className="auth-panel">
        <div className="auth-card">
          <div className="auth-heading">
            <span className="eyebrow">Bem-vindo à mesa</span>
            <h2>
              {mode === "login" ? "Entre na sua conta" : "Crie sua conta"}
            </h2>
            <p>Acesse suas mesas e encontre a regra que falta.</p>
          </div>

          {!isSupabaseConfigured ? (
            <div className="notice notice-error" role="alert">
              <strong>Falta conectar o Supabase.</strong>
              <span>
                Copie <code>frontend/.env.example</code> para{" "}
                <code>frontend/.env.local</code>, preencha URL e chave
                publicável e reinicie o Vite.
              </span>
            </div>
          ) : (
            <form className="stack-form" onSubmit={submit}>
              <label className="field-label" htmlFor="email">
                E-mail
              </label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="voce@exemplo.com"
              />
              <label className="field-label" htmlFor="password">
                Senha
              </label>
              <input
                id="password"
                type="password"
                autoComplete={
                  mode === "login" ? "current-password" : "new-password"
                }
                minLength={8}
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder="Mínimo de 8 caracteres"
              />
              {error && (
                <div className="inline-error" role="alert">
                  {error}
                </div>
              )}
              {message && (
                <div className="inline-success" role="status">
                  {message}
                </div>
              )}
              <button
                className="button button-primary full-width"
                type="submit"
                disabled={busy}
              >
                {busy
                  ? "Aguarde…"
                  : mode === "login"
                    ? "Entrar na mesa"
                    : "Criar conta"}
              </button>
            </form>
          )}
          {isSupabaseConfigured && (
            <p className="auth-switch">
              {mode === "login" ? "Ainda não tem conta?" : "Já tem uma conta?"}{" "}
              <button
                className="text-button"
                onClick={() => {
                  setMode(mode === "login" ? "signup" : "login");
                  setError("");
                  setMessage("");
                }}
              >
                {mode === "login" ? "Criar conta" : "Entrar"}
              </button>
            </p>
          )}
          <p className="auth-legal">
            Ao enviar livros, você verá um aviso sobre o processamento pelo
            Gemini gratuito e poderá escolher se aceita.
          </p>
        </div>
      </section>
    </main>
  );
}
