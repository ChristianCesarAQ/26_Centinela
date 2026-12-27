import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../../auth/useAuth";
import { SECTIONS } from "../../config/sections";
import { useAlerts } from "../../hooks/useAlerts";
import { useTheme } from "../../hooks/useTheme";
import { AppLayout } from "./AppLayout";
import { Sidebar } from "./Sidebar";

// Estructura común del panel. El estado de las alertas reside en este nivel para que la
// barra lateral y la sección activa compartan una sola consulta periódica.
export function PanelLayout() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const alertsState = useAlerts();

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
          unreadAlerts={alertsState.unreadCount}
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