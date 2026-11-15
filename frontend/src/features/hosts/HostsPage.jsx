import { PageHeader } from "../../components/ui/PageHeader";
import { useHosts } from "../../hooks/useHosts";
import { HostList } from "./HostList";
import { TopologyMap } from "./TopologyMap";

// Pantalla completa de la sección "Hosts".
export function HostsPage() {
  const { hosts, loading, error, release } = useHosts();

  return (
    <>
      <PageHeader
        title="Hosts"
        description="Estado de cada equipo en la red."
      />
      {loading && <p className="text-muted">Cargando hosts…</p>}
      {error && <p className="text-danger">No se pudieron cargar los hosts: {error}</p>}
      {!loading && !error && (
        <>
          <TopologyMap hosts={hosts} />
          <HostList hosts={hosts} onRelease={release} />
        </>
      )}
    </>
  );
}