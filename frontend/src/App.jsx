import { useState } from "react";
import { AppLayout } from "./components/layout/AppLayout";
import { Sidebar } from "./components/layout/Sidebar";
import { ComingSoon } from "./components/ui/ComingSoon";
import { SECTIONS } from "./config/sections";
import { AlertsPage } from "./features/alerts/AlertsPage";
import { HostsPage } from "./features/hosts/HostsPage";
import { useAlerts } from "./hooks/useAlerts";
import { useTheme } from "./hooks/useTheme";

function App() {
  const [section, setSection] = useState("hosts");
  const { toggleTheme } = useTheme();

  const { alerts, loading, error, actionError, busyId, approve, reject, keep, revert } =
    useAlerts();
  const pendingAlerts = alerts.filter((a) => a.status === "pending_approval").length;

  const current = SECTIONS.find((s) => s.id === section);

  let page;
  if (section === "hosts") {
    page = <HostsPage />;
  } else if (section === "alerts") {
    page = (
      <AlertsPage
        alerts={alerts}
        loading={loading}
        error={error}
        actionError={actionError}
        busyId={busyId}
        onApprove={approve}
        onReject={reject}
        onKeep={keep}
        onRevert={revert}
      />
    );
  } else {
    // Conocimiento y Bitácora se construyen en otros PR.
    page = <ComingSoon title={current.label} />;
  }

  return (
    <AppLayout
      sidebar={
        <Sidebar
          sections={SECTIONS}
          current={section}
          onSelect={setSection}
          pendingAlerts={pendingAlerts}
          onToggleTheme={toggleTheme}
        />
      }
    >
      {page}
    </AppLayout>
  );
}

export default App;
