import { Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../../auth/useAuth";
import { SECTIONS } from "../../config/sections";
import { useAlerts } from "../../hooks/useAlerts";
import { useContainmentMode } from "../../hooks/useContainmentMode";
import { useDocumentTitle } from "../../hooks/useDocumentTitle";
import { useTheme } from "../../hooks/useTheme";
import { AppLayout } from "./AppLayout";
import { Sidebar } from "./Sidebar";

// Estructura común del panel. El estado de las alertas reside en este nivel para que la
// barra lateral y la sección activa compartan una sola consulta periódica.
export function PanelLayout() {
  const { pathname } = useLocation();
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const alertsState = useAlerts();
  const simulatedMode = useContainmentMode();
  useDocumentTitle(SECTIONS.find(({ id }) => pathname.startsWith(`/panel/${id}`))?.label);

  return (
    <AppLayout
      sidebar={
        <Sidebar
          sections={SECTIONS}
          unreadAlerts={alertsState.unreadCount}
          simulatedMode={simulatedMode}
          theme={theme}
          onToggleTheme={toggleTheme}
          user={user}
          onLogout={logout}
        />
      }
    >
      <Outlet context={{ alertsState, simulatedMode }} />
    </AppLayout>
  );
}
