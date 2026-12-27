import { Button } from "../../components/ui/Button";
import { CONTAINMENT_TTL_SECONDS } from "../../config/constants";
import { formatCountdown } from "../../utils/format";
import { ContainmentCountdown } from "./ContainmentCountdown";

const busyClass = "disabled:cursor-wait disabled:opacity-50";
const rowClass = "mt-5 flex flex-wrap items-center gap-2.5 border-t border-line pt-4";

export function AlertActions({
  alert,
  busy,
  onApprove,
  onReject,
  onKeep,
  onRevert,
  onRetry,
  onContain,
  onResolve,
}) {
  if (alert.status === "pending_approval") {
    return (
      <div className={rowClass}>
        <Button
          variant="primary"
          disabled={busy}
          className={busyClass}
          onClick={() => onApprove(alert.id)}
        >
          Aprobar contención
        </Button>
        <Button disabled={busy} className={busyClass} onClick={() => onReject(alert.id)}>
          Rechazar
        </Button>
        <span className="text-[13.5px] text-muted md:ml-auto">
          Si se aprueba, se revierte sola en{" "}
          <b className="font-mono text-warn">
            {formatCountdown(
              alert.decision?.ttl_min ? alert.decision.ttl_min * 60 : CONTAINMENT_TTL_SECONDS,
            )}
          </b>{" "}
          sin confirmación
        </span>
      </div>
    );
  }

  if (alert.status === "approved") {
    return (
      <div className={rowClass}>
        <Button
          variant="primary"
          disabled={busy}
          className={busyClass}
          onClick={() => onContain(alert.id)}
        >
          Reintentar contención
        </Button>
        <Button disabled={busy} className={busyClass} onClick={() => onReject(alert.id)}>
          Descartar
        </Button>
        <span className="text-[13.5px] text-muted md:ml-auto">
          El aislamiento está autorizado, pero no se ha completado
        </span>
      </div>
    );
  }

  if (alert.status === "escalated") {
    return (
      <div className={rowClass}>
        <Button
          variant="primary"
          disabled={busy}
          className={busyClass}
          onClick={() => onResolve(alert.id)}
        >
          Marcar como atendida
        </Button>
      </div>
    );
  }

  if (alert.status === "contained") {
    // Sin fecha de expiración, la contención se mantiene hasta su liberación manual.
    const hasAutoRevert = Boolean(alert.containment_expires_at);
    return (
      <div className={rowClass}>
        {hasAutoRevert && (
          <Button
            variant="primary"
            disabled={busy}
            className={busyClass}
            onClick={() => onKeep(alert.id)}
          >
            Mantener contención
          </Button>
        )}
        <Button disabled={busy} className={busyClass} onClick={() => onRevert(alert.id)}>
          Revertir ahora
        </Button>
        {hasAutoRevert ? (
          <ContainmentCountdown expiresAt={alert.containment_expires_at} />
        ) : (
          <span className="text-[13.5px] text-muted md:ml-auto">
            Contención confirmada, sin reversión automática
          </span>
        )}
      </div>
    );
  }

  if (alert.status === "analysis_failed") {
    return (
      <div className={rowClass}>
        <Button
          variant="primary"
          disabled={busy}
          className={busyClass}
          onClick={() => onRetry(alert.id)}
        >
          Reintentar análisis
        </Button>
        <span className="text-[13.5px] text-muted md:ml-auto">
          Se agotaron los intentos automáticos
        </span>
      </div>
    );
  }

  return null;
}
