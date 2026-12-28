import { Navigate, Route, Routes, useOutletContext } from "react-router-dom";
import { ProtectedRoute } from "./auth/ProtectedRoute";
import { PanelLayout } from "./components/layout/PanelLayout";
import { AlertsPage } from "./features/alerts/AlertsPage";
import { AuditLogPage } from "./features/audit-log/AuditLogPage";
import { LoginPage } from "./features/auth/LoginPage";
import { HostsPage } from "./features/hosts/HostsPage";
import { KnowledgePage } from "./features/knowledge/KnowledgePage";
import { LandingPage } from "./features/landing/LandingPage";

function AlertsRoute() {
  const { alertsState: s, simulatedMode } = useOutletContext();
  return (
    <AlertsPage
      alerts={s.alerts}
      loading={s.loading}
      error={s.error}
      actionError={s.actionError}
      busyId={s.busyId}
      unreadError={s.unreadError}
      simulatedMode={simulatedMode}
      onApprove={s.approve}
      onReject={s.reject}
      onKeep={s.keep}
      onRevert={s.revert}
      onRetry={s.retry}
      onContain={s.contain}
      onResolve={s.resolve}
      onMarkRead={s.markRead}
    />
  );
}

function App() {
  return (
    <Routes>
      {/* Rutas públicas */}
      <Route path="/" element={<LandingPage />} />
      <Route path="/login" element={<LoginPage />} />

      <Route element={<ProtectedRoute />}>
        <Route path="/panel" element={<PanelLayout />}>
          <Route index element={<Navigate to="alerts" replace />} />
          <Route path="hosts" element={<HostsPage />} />
          <Route path="alerts" element={<AlertsRoute />} />
          <Route path="knowledge" element={<KnowledgePage />} />
          <Route path="audit-log" element={<AuditLogPage />} />
        </Route>
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default App;
