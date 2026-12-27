import { Card } from "../../components/ui/Card";
import { Chip } from "../../components/ui/Chip";
import { getBand } from "../../utils/scoring";
import { formatAlertId, formatRelativeTime, formatScore } from "../../utils/format";
import { BAND_BAR_CLASS, PRIORITY_LABELS, statusInfo } from "./alertLabels";

export function AlertList({ alerts, selectedId, onSelect }) {
  return (
    <Card className="overflow-hidden">
      {alerts.map((alert) => {
        const status = statusInfo(alert.status);
        const priority = PRIORITY_LABELS[alert.priority];
        const selected = alert.id === selectedId;
        const waitingConfirmation =
          alert.status === "contained" && Boolean(alert.containment_expires_at);

        return (
          <button
            key={alert.id}
            type="button"
            onClick={() => onSelect(alert.id)}
            aria-current={selected ? "true" : undefined}
            className="block w-full cursor-pointer border-b border-bg px-3.5 py-3 text-left last:border-b-0 hover:bg-surface-2 aria-[current=true]:bg-accent-soft aria-[current=true]:shadow-[inset_3px_0_0_var(--accent)]"
          >
            <span className="flex justify-between font-medium">
              <span>{alert.source_host ?? "Origen no disponible"}</span>
              <span className="font-mono text-[13px]">{formatScore(alert.score)}</span>
            </span>
            <span className="block text-xs text-muted">
              Destino: {alert.host_id}
            </span>
            <span className="block text-[13px] text-muted">
              {formatAlertId(alert.id)}, {formatRelativeTime(alert.detected_at)}
            </span>
            <span className="mt-1.5 flex flex-wrap gap-1.5">
              <Chip tone={status.tone}>{status.label}</Chip>
              {priority && <Chip tone={priority.tone}>{priority.label}</Chip>}
              {waitingConfirmation && <Chip tone="muted">Esperando confirmación</Chip>}
              {!alert.is_read && (
                <span className="inline-flex items-center gap-1 text-xs font-medium text-accent">
                  <span className="size-1.5 rounded-full bg-accent" aria-hidden="true" />
                  No leída
                </span>
              )}
            </span>
            <span className="mt-2.5 block h-1 rounded-sm bg-bg" aria-hidden="true">
              <span
                className={`block h-full rounded-sm ${BAND_BAR_CLASS[getBand(alert.score)]}`}
                style={{ width: `${alert.score * 100}%` }}
              />
            </span>
          </button>
        );
      })}
    </Card>
  );
}
