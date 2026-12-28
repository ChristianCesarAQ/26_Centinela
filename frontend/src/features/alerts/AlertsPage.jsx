import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, MagnifyingGlass, X } from "@phosphor-icons/react";
import { Card } from "../../components/ui/Card";
import { PageHeader } from "../../components/ui/PageHeader";
import { useAlertDetail } from "../../hooks/useAlertDetail";
import { useMediaQuery } from "../../hooks/useMediaQuery";
import { statusInfo } from "./alertLabels";
import { filterAlerts } from "./alertFilters";
import { AlertDetail } from "./AlertDetail";
import { AlertList } from "./AlertList";

const statusOptions = [
  "escalated",
  "received",
  "analysis_failed",
  "pending_approval",
  "approved",
  "contained",
  "logged",
  "log_only",
  "rejected",
  "reverted",
  "resolved",
];

// Recibe el estado de useAlerts() desde PanelLayout, que lo comparte con el contador de la
// barra lateral para que ambos muestren siempre los mismos datos.
export function AlertsPage({
  alerts,
  loading,
  error,
  actionError,
  busyId,
  unreadError,
  simulatedMode,
  onApprove,
  onReject,
  onKeep,
  onRevert,
  onRetry,
  onContain,
  onResolve,
  onMarkRead,
}) {
  const [selectedId, setSelectedId] = useState(null);
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const filteredAlerts = useMemo(
    () => filterAlerts(alerts, query, statusFilter),
    [alerts, query, statusFilter],
  );
  // En pantallas estrechas la lista y el detalle se alternan, por lo que no se abre ninguna
  // alerta por defecto: quedaría marcada como leída sin haberse mostrado.
  const sideBySide = useMediaQuery("(min-width: 48rem)");
  const selected =
    filteredAlerts.find((alert) => alert.id === selectedId) ??
    (sideBySide ? filteredAlerts[0] : null) ??
    null;
  const showList = sideBySide || !selected;
  const detailRef = useRef(null);
  const lastOpenedId = useRef(null);
  const { extra, error: detailError } = useAlertDetail(selected);
  const shown = selected && selected.features == null && extra ? { ...selected, ...extra } : selected;
  const detailReady = shown != null && shown.features != null;
  const hasFilters = query.trim() !== "" || statusFilter !== "all";
  const selectedAlertId = selected?.id;
  const selectedIsRead = selected?.is_read;

  useEffect(() => {
    if (selectedAlertId && !selectedIsRead) onMarkRead?.(selectedAlertId);
  }, [selectedAlertId, selectedIsRead, onMarkRead]);

  // Al alternar entre lista y detalle, el foco acompaña al contenido visible.
  useEffect(() => {
    if (sideBySide) return;
    if (selectedAlertId) {
      lastOpenedId.current = selectedAlertId;
      window.scrollTo(0, 0);
      detailRef.current?.focus({ preventScroll: true });
    } else if (lastOpenedId.current) {
      document.getElementById(`alert-${lastOpenedId.current}`)?.focus();
      lastOpenedId.current = null;
    }
  }, [selectedAlertId, sideBySide]);

  function clearFilters() {
    setQuery("");
    setStatusFilter("all");
  }

  return (
    <>
      {showList && (
        <PageHeader
          title="Alertas"
          description="Propuestas del agente. Cada una llega con la evidencia que la sustenta."
        />
      )}
      {loading && <p className="text-muted">Cargando alertas…</p>}
      {error && <p className="text-danger">No se pudieron cargar las alertas: {error}</p>}
      {unreadError && (
        <p role="status" className="mb-3 text-muted">
          No se pudo consultar el contador de alertas no leídas: {unreadError}
        </p>
      )}
      {actionError && (
        <p role="alert" className="mb-3 text-danger">
          No se pudo completar la acción: {actionError}
        </p>
      )}
      {!loading && !error && alerts.length === 0 && (
        <p className="text-muted">No hay alertas por ahora.</p>
      )}
      {showList && alerts.length > 0 && (
        <section
          aria-label="Buscar y filtrar alertas"
          className="mb-4 rounded-xl border border-line bg-surface p-3"
        >
          <div className="grid gap-2.5 sm:grid-cols-[minmax(220px,1fr)_minmax(180px,auto)_auto]">
            <label className="relative block">
              <MagnifyingGlass
                size={18}
                className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-muted"
                aria-hidden="true"
              />
              <span className="sr-only">Buscar por host, identificador o estado</span>
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Buscar host, alerta o estado"
                className="h-10 w-full rounded-lg border border-line bg-bg pl-10 pr-3 text-sm outline-none transition placeholder:text-muted focus:border-accent focus:ring-2 focus:ring-accent/20"
              />
            </label>
            <label className="flex h-10 items-center gap-2 rounded-lg border border-line bg-bg px-3 focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/20">
              <span className="shrink-0 text-xs text-muted">Estado</span>
              <select
                aria-label="Filtrar alertas por estado"
                value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value)}
                className="min-w-0 flex-1 bg-transparent text-sm outline-none"
              >
                <option value="all">Todos</option>
                {statusOptions.map((status) => (
                  <option key={status} value={status}>
                    {statusInfo(status).label}
                  </option>
                ))}
              </select>
            </label>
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
          <p aria-live="polite" className="mt-2 px-1 text-xs text-muted">
            {filteredAlerts.length} de {alerts.length} alertas
          </p>
        </section>
      )}
      {alerts.length > 0 && filteredAlerts.length === 0 && (
        <Card className="p-6 text-center">
          <p className="font-medium">No hay alertas que coincidan con la búsqueda.</p>
          <p className="mt-1 text-sm text-muted">Prueba con otros términos o filtros.</p>
        </Card>
      )}
      {filteredAlerts.length > 0 && (
        <div className="grid items-start gap-4 md:grid-cols-[300px_minmax(0,1fr)]">
          {showList && (
            <AlertList
              alerts={filteredAlerts}
              selectedId={selected?.id}
              onSelect={setSelectedId}
            />
          )}
          {selected && (
            <section
              ref={detailRef}
              tabIndex={-1}
              aria-label="Detalle de la alerta"
              className="outline-none"
            >
              {!sideBySide && (
                <button
                  type="button"
                  onClick={() => setSelectedId(null)}
                  className="mb-3 inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-md pr-2 text-sm font-medium text-accent focus-visible:outline-2 focus-visible:outline-accent"
                >
                  <ArrowLeft size={17} aria-hidden="true" />
                  Volver a las alertas
                </button>
              )}
              {detailReady ? (
                <AlertDetail
                  alert={shown}
                  busy={busyId === selected.id}
                  simulatedMode={simulatedMode}
                  onApprove={onApprove}
                  onReject={onReject}
                  onKeep={onKeep}
                  onRevert={onRevert}
                  onRetry={onRetry}
                  onContain={onContain}
                  onResolve={onResolve}
                />
              ) : (
                <Card className="p-5 text-muted">
                  {detailError
                    ? `No se pudo cargar el detalle: ${detailError}`
                    : "Cargando detalle…"}
                </Card>
              )}
            </section>
          )}
        </div>
      )}
    </>
  );
}