import {
  BookOpenCheck,
  LogOut,
  Plus,
  ScrollText,
  Sparkles,
} from "lucide-react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/useAuth";

export function AppLayout() {
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const campaignMatch = location.pathname.match(/\/app\/campaigns\/([^/]+)/);
  const campaignId = campaignMatch?.[1];

  async function handleSignOut() {
    await signOut();
    navigate("/login", { replace: true });
  }

  return (
    <div className="app-frame">
      <aside className="sidebar">
        <NavLink
          to="/app"
          className="brand-lockup"
          aria-label="SemPausa RPG, início"
        >
          <span className="brand-mark">
            <BookOpenCheck size={20} strokeWidth={2.2} />
          </span>
          <span className="brand-name">
            sem<span>pausa</span>
          </span>
        </NavLink>

        <div className="sidebar-section-label">Sua mesa</div>
        <nav className="main-nav" aria-label="Navegação principal">
          <NavLink
            to="/app"
            end
            className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
          >
            <ScrollText size={18} />
            <span>Minhas mesas</span>
          </NavLink>
          {campaignId ? (
            <NavLink
              to={`/app/campaigns/${campaignId}`}
              className={({ isActive }) =>
                `nav-item ${isActive ? "active" : ""}`
              }
            >
              <Sparkles size={18} />
              <span>Consultar regras</span>
            </NavLink>
          ) : (
            <button
              className="nav-item nav-button"
              onClick={() => navigate("/app?create=1")}
            >
              <Plus size={18} />
              <span>Criar mesa</span>
            </button>
          )}
        </nav>

        <div className="sidebar-bottom">
          <div className="sidebar-note">
            <span className="note-icon">
              <Sparkles size={15} />
            </span>
            <p>
              Menos busca.
              <br />
              <strong>Mais aventura.</strong>
            </p>
          </div>
          <div className="user-row">
            <div className="avatar">
              {user?.email?.slice(0, 1).toUpperCase() ?? "J"}
            </div>
            <div className="user-details">
              <span className="user-label">Conta ativa</span>
              <span className="user-email" title={user?.email ?? ""}>
                {user?.email}
              </span>
            </div>
            <button
              className="icon-button dark"
              onClick={handleSignOut}
              aria-label="Sair"
            >
              <LogOut size={17} />
            </button>
          </div>
        </div>
      </aside>

      <main className="main-area">
        <div className="mobile-brand">
          <NavLink
            to="/app"
            className="brand-lockup"
            aria-label="SemPausa RPG, início"
          >
            <span className="brand-mark">
              <BookOpenCheck size={18} />
            </span>
            <span className="brand-name">
              sem<span>pausa</span>
            </span>
          </NavLink>
          <button
            className="icon-button"
            onClick={handleSignOut}
            aria-label="Sair"
          >
            <LogOut size={18} />
          </button>
        </div>
        <Outlet />
      </main>
    </div>
  );
}
