import { useState } from "react";
import { Card } from "../../components/ui/Card";
import { PageHeader } from "../../components/ui/PageHeader";
import { useAlertDetail } from "../../hooks/useAlertDetail";
import { AlertDetail } from "./AlertDetail";
import { AlertList } from "./AlertList";

// Recibe lo que devuelve useAlerts(); App.jsx lo llama una sola vez para que
// el contador del Sidebar y esta pantalla compartan los mismos datos.
export function AlertsPage({
  alerts,
  loading,
  error,
  actionError,
  busyId,
  onApprove,
  onReject,
  onKeep,
  onRevert,
}) {
  const [selectedId, setSelectedId] = useState(null);
  // Mientras no se elija una (o si desaparece), se muestra la primera.
  const selected = alerts.find((a) => a.id === selectedId) ?? alerts[0] ?? null;
  const { extra, error: detailError } = useAlertDetail(selected);
  const shown = selected && selected.features == null && extra ? { ...selected, ...extra } : selected;
  const detailReady = shown != null && shown.features != null;

  return (
    <>
      <PageHeader
        title="Alertas"
        description="Propuestas del agente. Cada una llega con la evidencia que la sustenta."
      />
      {loading && <p className="text-muted">Cargando alertas…</p>}
      {error && <p className="text-danger">No se pudieron cargar las alertas: {error}</p>}
      {actionError && (
        <p role="alert" className="mb-3 text-danger">
          No se pudo completar la acción: {actionError}
        </p>
      )}
      {!loading && !error && alerts.length === 0 && (
        <p className="text-muted">No hay alertas por ahora.</p>
      )}
      {selected && (
        <div className="grid items-start gap-4 md:grid-cols-[300px_1fr]">
          <AlertList alerts={alerts} selectedId={selected.id} onSelect={setSelectedId} />
          {detailReady ? (
            <AlertDetail
              alert={shown}
              busy={busyId === selected.id}
              onApprove={onApprove}
              onReject={onReject}
              onKeep={onKeep}
              onRevert={onRevert}
            />
          ) : (
            <Card className="p-5 text-muted">
              {detailError ? `No se pudo cargar el detalle: ${detailError}` : "Cargando detalle…"}
            </Card>
          )}
        </div>
      )}
    </>
  );
}