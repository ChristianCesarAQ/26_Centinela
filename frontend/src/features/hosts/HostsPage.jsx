import { useMemo, useState } from "react";
import {
  CheckCircle,
  DesktopTower,
  MagnifyingGlass,
  ShieldCheck,
  ShieldWarning,
  X,
} from "@phosphor-icons/react";
import { useAuth } from "../../auth/useAuth";
import { Button } from "../../components/ui/Button";
import { PageHeader } from "../../components/ui/PageHeader";
import { USE_MOCK_HOSTS } from "../../config/constants";
import { useHosts } from "../../hooks/useHosts";
import { HostList } from "./HostList";

export function HostsPage() {
  const { user, csrfToken } = useAuth();
  const {
    hosts,
    loading,
    error,
    actionError,
    busyId,
    busyAction,
    release,
    keep,
    reload,
  } = useHosts(csrfToken);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const [protection, setProtection] = useState("all");

  const counts = useMemo(
    () => ({
      total: hosts.length,
      normal: hosts.filter((host) => host.status === "normal").length,
      quarantined: hosts.filter((host) => host.status === "quarantined").length,
      protected: hosts.filter((host) => host.protected || host.status === "protected").length,
      activeAlerts: hosts.reduce((total, host) => total + (host.activeAlerts ?? 0), 0),
    }),
    [hosts],
  );
  const filteredHosts = useMemo(() => {
    const normalizedQuery = query.trim().toLocaleLowerCase();
    return hosts.filter((host) => {
      const matchesQuery =
        !normalizedQuery ||
        host.name.toLocaleLowerCase().includes(normalizedQuery) ||
        host.ip.toLocaleLowerCase().includes(normalizedQuery);
      const matchesStatus = status === "all" || host.status === status;
      const isProtected = host.protected || host.status === "protected";
      const matchesProtection =
        protection === "all" ||
        (protection === "protected" && isProtected) ||
        (protection === "unprotected" && !isProtected);
      return matchesQuery && matchesStatus && matchesProtection;
    });
  }, [hosts, protection, query, status]);

  const hasFilters = query.trim() !== "" || status !== "all" || protection !== "all";

  function clearFilters() {
    setQuery("");
    setStatus("all");
    setProtection("all");
  }

  return (
    <>
      <PageHeader
        title="Hosts"
        description="Inventario de equipos, estado de contención y actividad reciente."
      />
      {loading && hosts.length === 0 && (
        <p role="status" className="text-sm text-muted">Cargando inventario desde el backend…</p>
      )}
      {error && (
        <div role="alert" className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          <span>
            {hosts.length
              ? `No se pudo actualizar el inventario; se muestran los últimos datos cargados. ${error}`
              : `No se pudo cargar el inventario. ${error}`}
          </span>
          <Button size="sm" onClick={reload}>Reintentar</Button>
        </div>
      )}
      {actionError && (
        <p role="alert" className="mb-4 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          No se pudo completar la acción: {actionError}
        </p>
      )}
      {!loading && error && hosts.length === 0 && (
        <p className="text-sm text-muted">Comprueba que el backend esté disponible y vuelve a intentar.</p>
      )}
      {hosts.length > 0 && (
        <>
          <section aria-label="Resumen de hosts" className="mb-4 grid grid-cols-2 gap-3 xl:grid-cols-4">
            <MetricCard label="Inventariados" value={counts.total} icon={DesktopTower} tone="accent" />
            <MetricCard label="Operativos" value={counts.normal} icon={CheckCircle} tone="ok" />
            <MetricCard label="En cuarentena" value={counts.quarantined} icon={ShieldWarning} tone="danger" />
            <MetricCard label="Protegidos" value={counts.protected} icon={ShieldCheck} tone="warn" />
          </section>

          <section aria-label="Filtros de hosts" className="mb-5 rounded-xl border border-line bg-surface p-3">
            <div className="grid gap-2.5 lg:grid-cols-[minmax(240px,1.5fr)_repeat(2,minmax(170px,1fr))_auto]">
              <label className="relative block">
                <MagnifyingGlass
                  size={18}
                  className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-muted"
                  aria-hidden="true"
                />
                <span className="sr-only">Buscar por nombre o dirección IP</span>
                <input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="Buscar host o dirección IP"
                  className="h-10 w-full rounded-lg border border-line bg-bg pl-10 pr-3 text-sm outline-none transition placeholder:text-muted focus:border-accent focus:ring-2 focus:ring-accent/20"
                />
              </label>
              <FilterSelect label="Estado" value={status} onChange={setStatus}>
                <option value="all">Todos</option>
                <option value="normal">Operativo</option>
                <option value="quarantined">En cuarentena</option>
                <option value="protected">Protegido</option>
              </FilterSelect>
              <FilterSelect label="Protección" value={protection} onChange={setProtection}>
                <option value="all">Todos</option>
                <option value="protected">Protegidos</option>
                <option value="unprotected">No protegidos</option>
              </FilterSelect>
              <button
                type="button"
                onClick={clearFilters}
                disabled={!hasFilters}
                className="inline-flex h-10 items-center justify-center gap-1.5 rounded-lg px-3 text-sm font-medium text-muted transition hover:bg-surface-2 hover:text-ink disabled:cursor-not-allowed disabled:opacity-40 max-sm:disabled:hidden"
              >
                <X size={16} aria-hidden="true" />
                Limpiar
              </button>
            </div>
            <div className="mt-2 flex flex-wrap justify-between gap-2 px-1 text-xs text-muted">
              <p aria-live="polite">{filteredHosts.length} de {hosts.length} hosts</p>
              <p>{counts.activeAlerts} alertas activas en el inventario</p>
            </div>
          </section>

          <HostList
            hosts={filteredHosts}
            onRelease={release}
            onKeep={keep}
            busyId={busyId}
            busyAction={busyAction}
            canRelease={user?.role === "admin"}
            canKeep={user?.role === "admin" && !USE_MOCK_HOSTS}
          />
        </>
      )}
    </>
  );
}

const metricTones = {
  accent: "text-accent bg-accent/10",
  ok: "text-ok bg-ok-soft",
  danger: "text-danger bg-danger-soft",
  warn: "text-warn bg-warn-soft",
};

function MetricCard({ label, value, icon: Icon, tone }) {
  return (
    <article className="rounded-xl border border-line bg-surface px-3.5 py-3">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm font-medium text-muted">{label}</p>
        <span className={`grid size-8 place-items-center rounded-lg ${metricTones[tone]}`}>
          <Icon size={18} weight="duotone" aria-hidden="true" />
        </span>
      </div>
      <p className="mt-1 text-2xl leading-none font-semibold">{value}</p>
    </article>
  );
}

function FilterSelect({ label, value, onChange, children }) {
  const id = `host-filter-${label.toLocaleLowerCase()}`;
  return (
    <label htmlFor={id} className="flex h-10 items-center gap-2 rounded-lg border border-line bg-bg px-3 focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/20">
      <span className="shrink-0 text-xs text-muted">{label}</span>
      <select
        id={id}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="min-w-0 flex-1 bg-transparent text-sm outline-none"
      >
        {children}
      </select>
    </label>
  );
}
