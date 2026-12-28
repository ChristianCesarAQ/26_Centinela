import { useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { PageHeader } from "../../components/ui/PageHeader";
import { useAuditEvents } from "../../hooks/useAuditEvents";

const EMPTY_FILTERS = {
  eventType: "",
  entityType: "",
  entityId: "",
};

const EVENT_LABELS = {
  action_executed: "Contención ejecutada",
  action_failed: "Contención fallida",
  action_manually_released: "Contención liberada manualmente",
  action_release_failed: "Error al liberar la contención",
  action_released: "Contención revertida",
  action_ttl_disabled: "Vencimiento de contención desactivado",
  admin_bootstrapped: "Administrador inicial creado",
  alert_received: "Alerta recibida",
  alert_resolved: "Alerta atendida",
  analysis_failed: "Análisis fallido",
  analysis_retried: "Análisis reintentado",
  containment_lost: "Contención perdida: el equipo ya no estaba aislado",
  containment_retried: "Contención reintentada",
  auth_google_login: "Inicio de sesión con Google",
  auth_google_registered: "Registro con Google",
  auth_login: "Inicio de sesión",
  auth_login_failed: "Intento de inicio de sesión fallido",
  auth_logout: "Cierre de sesión",
  decision_approved: "Decisión aprobada",
  decision_rejected: "Decisión rechazada",
  policy_decision_recorded: "Decisión de política registrada",
  user_registered: "Usuario registrado",
};

function eventLabel(eventType) {
  return EVENT_LABELS[eventType] ?? eventType.replaceAll("_", " ");
}

function formatDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("es-ES", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function AuditLogPage() {
  const audit = useAuditEvents();
  const [draftFilters, setDraftFilters] = useState(EMPTY_FILTERS);

  function updateFilter(event) {
    const { name, value } = event.target;
    setDraftFilters((current) => ({ ...current, [name]: value }));
  }

  function submitFilters(event) {
    event.preventDefault();
    audit.applyFilters(draftFilters);
  }

  function clearFilters() {
    setDraftFilters(EMPTY_FILTERS);
    audit.applyFilters(EMPTY_FILTERS);
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <PageHeader
          title="Bitácora"
          description="Historial cronológico de alertas, decisiones, acciones y accesos."
        />
        <Button size="sm" onClick={audit.refresh} disabled={audit.loading}>
          {audit.loading ? "Actualizando..." : "Actualizar"}
        </Button>
      </div>

      <Card className="p-3.5">
        <form
          onSubmit={submitFilters}
          className="grid gap-3 md:grid-cols-2 xl:grid-cols-[1fr_1fr_1fr_auto_auto]"
        >
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-muted">Tipo de evento</span>
            <input
              name="eventType"
              value={draftFilters.eventType}
              onChange={updateFilter}
              placeholder="p. ej. alert_received"
              className="h-10 w-full rounded-md border border-line bg-bg px-3 text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
            />
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-muted">Tipo de entidad</span>
            <input
              name="entityType"
              value={draftFilters.entityType}
              onChange={updateFilter}
              placeholder="p. ej. alert, action, user"
              className="h-10 w-full rounded-md border border-line bg-bg px-3 text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
            />
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-muted">ID de entidad</span>
            <input
              name="entityId"
              value={draftFilters.entityId}
              onChange={updateFilter}
              placeholder="UUID o identificador"
              className="h-10 w-full rounded-md border border-line bg-bg px-3 font-mono text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
            />
          </label>
          <Button type="submit" variant="primary" className="self-end">
            Filtrar
          </Button>
          <Button type="button" className="self-end" onClick={clearFilters}>
            Limpiar
          </Button>
        </form>
      </Card>

      {audit.error && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger"
        >
          <span>No se pudo cargar la bitácora: {audit.error}</span>
          <Button size="sm" onClick={audit.refresh}>Reintentar</Button>
        </div>
      )}

      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
          <h2 className="font-medium">Eventos registrados</h2>
          <p aria-live="polite" className="text-sm text-muted">
            {audit.total} {audit.total === 1 ? "evento" : "eventos"}
          </p>
        </div>

        {audit.loading ? (
          <p role="status" className="px-4 py-8 text-center text-sm text-muted">
            Cargando eventos...
          </p>
        ) : !audit.error && audit.events.length === 0 ? (
          <p className="px-4 py-8 text-center text-sm text-muted">
            No hay eventos que coincidan con los filtros.
          </p>
        ) : audit.events.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="bg-surface-2 text-xs text-muted">
                <tr>
                  <th scope="col" className="px-4 py-3 font-medium">Fecha y hora</th>
                  <th scope="col" className="px-4 py-3 font-medium">Evento</th>
                  <th scope="col" className="px-4 py-3 font-medium">Entidad</th>
                  <th scope="col" className="px-4 py-3 font-medium">Identificador</th>
                  <th scope="col" className="px-4 py-3 font-medium">Usuario</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {audit.events.map((item) => (
                  <tr key={item.audit_id} className="align-top hover:bg-surface-2/50">
                    <td className="whitespace-nowrap px-4 py-3 text-muted">
                      <time dateTime={item.occurred_at}>{formatDate(item.occurred_at)}</time>
                    </td>
                    <td className="px-4 py-3 font-medium capitalize">
                      {eventLabel(item.event_type)}
                    </td>
                    <td className="px-4 py-3 capitalize text-muted">
                      {item.entity_type}
                    </td>
                    <td className="max-w-[260px] break-all px-4 py-3 font-mono text-xs">
                      {item.entity_id}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-muted">
                      {item.user_id == null ? "Sistema" : `#${item.user_id}`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}

        <footer className="flex items-center justify-between border-t border-line px-4 py-3">
          <span className="text-xs text-muted">
            Página {audit.page} de {audit.pageCount}
          </span>
          <div className="flex gap-2">
            <Button
              size="sm"
              onClick={() => audit.setPage((page) => page - 1)}
              disabled={audit.page <= 1 || audit.loading}
            >
              Anterior
            </Button>
            <Button
              size="sm"
              onClick={() => audit.setPage((page) => page + 1)}
              disabled={audit.page >= audit.pageCount || audit.loading}
            >
              Siguiente
            </Button>
          </div>
        </footer>
      </Card>
    </div>
  );
}
