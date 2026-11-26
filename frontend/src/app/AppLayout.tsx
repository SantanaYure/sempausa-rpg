import { useEffect } from "react";
import { Outlet, useNavigate } from "react-router";
import { AppHeader } from "@/components/layout/AppHeader";

export function AppLayout() {
  const navigate = useNavigate();

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.altKey && event.key === "1") {
        event.preventDefault();
        navigate("/");
      } else if (event.altKey && event.key === "2") {
        event.preventDefault();
        navigate("/consulta");
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [navigate]);

  return (
    <div className="app-shell flex min-h-screen flex-col text-ink-primary">
      <AppHeader />
      <main className="mx-auto flex w-full max-w-7xl flex-1 flex-col px-4 py-8 sm:px-6 sm:py-10">
        <Outlet />
      </main>
    </div>
  );
}
