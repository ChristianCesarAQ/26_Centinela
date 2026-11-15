import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../../auth/useAuth";
import { SECTIONS } from "../../config/sections";
import { useAlerts } from "../../hooks/useAlerts";
import { useTheme } from "../../hooks/useTheme";
import { AppLayout } from "./AppLayout";
import { Sidebar } from "./Sidebar";

// Marco del panel: barra lateral + la sección activa (<Outlet />).
// El estado de alertas vive aquí para que la barra (contador) y la pantalla lo compartan.
export function PanelLayout() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const alertsState = useAlerts();

  const pendingAlerts = alertsState.alerts.filter(
    (alert) => alert.status === "pending_approval",
  ).length;
  const current =
    SECTIONS.find((section) => pathname.startsWith(`/panel/${section.id}`))?.id ??
    SECTIONS[0].id;

  return (
    <AppLayout
      sidebar={
        <Sidebar
          sections={SECTIONS}
          current={current}
          onSelect={(id) => navigate(`/panel/${id}`)}
          pendingAlerts={pendingAlerts}
          theme={theme}
          onToggleTheme={toggleTheme}
          user={user}
          onLogout={logout}
        />
      }
    >
      <Outlet context={{ alertsState }} />
    </AppLayout>
  );
}