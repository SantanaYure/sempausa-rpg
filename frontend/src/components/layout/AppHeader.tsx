import { BookOpen, Dices, Loader2, Sparkles } from "lucide-react";
import { Link, NavLink } from "react-router";
import { useWorkspace } from "@/app/WorkspaceContext";
import { Badge } from "@/components/ui/Badge";

export function AppHeader() {
  const { readyDocuments, processingCount } = useWorkspace();

  return (
    <header className="sticky top-0 z-30 w-full bg-canvas px-2 pt-2 sm:px-4 sm:pt-3">
      <div className="mx-auto w-full max-w-7xl">
        <div className="glass-surface flex min-h-14 items-center justify-between gap-1 rounded-full px-3 sm:px-5">
          <Link
            to="/"
            className="flex items-center gap-1.5 rounded-md sm:gap-2.5"
          >
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-lilac-400/10 text-lilac-300">
              <Dices className="h-4 w-4" />
            </span>
            <span className="font-[var(--font-display)] text-base font-bold tracking-tight">
              <span className="text-ink-primary">sempausa</span>
              <span className="text-orange-500">-rpg</span>
            </span>
          </Link>

          <nav
            aria-label="Navegação principal"
            className="flex items-center gap-1"
          >
            <NavLink
              to="/"
              end
              className={({ isActive }) =>
                `inline-flex min-h-11 items-center gap-1.5 rounded-full px-2.5 sm:px-4 text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-ink-primary/10 text-lilac-200"
                    : "text-ink-secondary hover:bg-surface-2 hover:text-ink-primary"
                }`
              }
            >
              <BookOpen className="hidden h-4 w-4 sm:block" />
              <span>Biblioteca</span>
            </NavLink>

            <NavLink
              to="/consulta"
              className={({ isActive }) =>
                `inline-flex min-h-11 items-center gap-1.5 rounded-full px-2.5 sm:px-4 text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-ink-primary/10 text-lilac-200"
                    : "text-ink-secondary hover:bg-surface-2 hover:text-ink-primary"
                }`
              }
            >
              <Sparkles className="hidden h-4 w-4 sm:block" />
              <span>Consulta</span>
              {readyDocuments.length > 0 && (
                <span className="hidden text-xs text-ink-secondary max-sm:inline">
                  {readyDocuments.length}
                </span>
              )}
            </NavLink>
          </nav>

          <div className="hidden items-center sm:flex">
            {processingCount > 0 ? (
              <Badge variant="lilac">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Indexando {processingCount}...
              </Badge>
            ) : readyDocuments.length > 0 ? (
              <Badge variant="ready">
                {readyDocuments.length}{" "}
                {readyDocuments.length === 1 ? "livro pronto" : "livros prontos"}
              </Badge>
            ) : (
              <Badge variant="neutral">Nenhum livro</Badge>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
