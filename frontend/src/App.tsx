import { Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { AppLayout } from "./components/AppLayout";
import { useAuth } from "./context/useAuth";
import { AuthPage } from "./pages/AuthPage";
import { CampaignPage } from "./pages/CampaignPage";
import { DashboardPage } from "./pages/DashboardPage";
import { HistoryPage } from "./pages/HistoryPage";
import { JoinCampaignPage } from "./pages/JoinCampaignPage";
import { isSupabaseConfigured } from "./lib/supabase";
import "./App.css";

function ProtectedRoute() {
  const { session, loading } = useAuth();
  const location = useLocation();

  if (loading)
    return (
      <div className="centered-state">
        <span className="spinner" />
        <p>Preparando sua mesa…</p>
      </div>
    );
  if (!isSupabaseConfigured || !session) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  return <Outlet />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<AuthPage />} />
      <Route element={<ProtectedRoute />}>
        <Route path="/join" element={<JoinCampaignPage />} />
        <Route path="/app" element={<AppLayout />}>
          <Route index element={<DashboardPage />} />
          <Route path="campaigns/:campaignId" element={<CampaignPage />} />
          <Route
            path="campaigns/:campaignId/history"
            element={<HistoryPage />}
          />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/app" replace />} />
    </Routes>
  );
}
