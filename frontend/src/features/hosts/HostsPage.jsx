import { PageHeader } from "../../components/ui/PageHeader";
import { useHosts } from "../../hooks/useHosts";
import { HostList } from "./HostList";
import { TopologyMap } from "./TopologyMap";

// Pantalla completa de la sección "Hosts".
export function HostsPage() {
  const { hosts, loading, error, actionError, release } = useHosts();

  return (
    <>
      <PageHeader
        title="Hosts"
        description="Estado de cada equipo en la red."
      />
      {loading && <p className="text-muted">Cargando hosts…</p>}
      {error && <p className="text-danger">No se pudieron cargar los hosts: {error}</p>}
      {actionError && (
        <p role="alert" className="mb-3 text-danger">
          No se pudo liberar el host: {actionError}
        </p>
      )}
      {!loading && !error && (
        <>
          <TopologyMap hosts={hosts} />
          <HostList hosts={hosts} onRelease={release} />
        </>
      )}
    </>
  );
}