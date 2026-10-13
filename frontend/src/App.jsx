import { useState } from "react";
import { AppLayout } from "./components/layout/AppLayout";
import { Sidebar } from "./components/layout/Sidebar";
import { ComingSoon } from "./components/ui/ComingSoon";
import { SECTIONS } from "./config/sections";
import { HostsPage } from "./features/hosts/HostsPage";
import { useTheme } from "./hooks/useTheme";

function App() {
  const [section, setSection] = useState("hosts");
  const { toggleTheme } = useTheme();

  const current = SECTIONS.find((s) => s.id === section);

  return (
    <AppLayout
      sidebar={
        <Sidebar
          sections={SECTIONS}
          current={section}
          onSelect={setSection}
          pendingAlerts={0} // [DEMO] se calculará con las alertas reales en el PR 2
          onToggleTheme={toggleTheme}
        />
      }
    >
      {/* Solo Hosts está construido en este PR; el resto es un marcador. */}
      {section === "hosts" ? <HostsPage /> : <ComingSoon title={current.label} />}
    </AppLayout>
  );
}

export default App;