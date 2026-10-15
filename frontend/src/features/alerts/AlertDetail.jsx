import { Card } from "../../components/ui/Card";
import { Chip } from "../../components/ui/Chip";
import { formatNumber, formatRelativeTime } from "../../utils/format";
import { AlertActions } from "./AlertActions";
import { ALERT_STATUS, FEATURE_LABELS } from "./alertLabels";
import { ScoreScale } from "./ScoreScale";

const evidenceClass = "mb-3 rounded-md bg-surface-2 px-3 py-2.5 text-sm";

export function AlertDetail({ alert, busy, onApprove, onReject, onKeep, onRevert }) {
  const status = ALERT_STATUS[alert.status];
  const context = alert.retrieved_context;

  return (
    <Card className="p-5">
      <h2 className="text-lg font-semibold">{alert.host_id}</h2>
      <p className="mb-2 text-sm text-muted">
        {alert.id}, {formatRelativeTime(alert.detected_at)}
      </p>
      <Chip tone={status.tone}>{status.label}</Chip>

      <ScoreScale score={alert.score} />

      <div className="grid gap-5 md:grid-cols-2">
        <section>
          <h3 className="mb-2 text-sm font-semibold">Qué se observó</h3>
          <dl>
            {Object.entries(alert.features).map(([key, value]) => {
              const meta = FEATURE_LABELS[key] ?? { label: key };
              return (
                <div
                  key={key}
                  className="flex justify-between border-b border-line py-1.5 text-sm"
                >
                  <dt className="text-muted">{meta.label}</dt>
                  <dd className="font-medium">
                    {formatNumber(value)}
                    {meta.unit ?? ""}
                  </dd>
                </div>
              );
            })}
          </dl>
        </section>

        <section>
          <h3 className="mb-2 text-sm font-semibold">Contexto recuperado</h3>
          {context ? (
            <>
              <div className={evidenceClass}>{context.text}</div>
              <p className="-mt-1.5 mb-3 text-[13px] text-muted">
                Fuente: <span className="font-mono">{context.source.document_id}</span>
                , fragmento {context.source.fragment_index + 1}
              </p>
            </>
          ) : (
            <div className={`${evidenceClass} text-muted`}>
              El RAG no encontró contexto relevante para esta alerta.
            </div>
          )}

          <h3 className="mb-2 text-sm font-semibold">Razonamiento</h3>
          <div className={evidenceClass}>{alert.reasoning}</div>
        </section>
      </div>

      {alert.policy_checks.length > 0 && (
        <section className="mt-3.5">
          <h3 className="mb-2 text-sm font-semibold">Revisión de políticas</h3>
          <ul>
            {alert.policy_checks.map((check) => (
              <li key={check.rule} className="py-1 text-sm">
                <span
                  aria-hidden="true"
                  className={`mr-1.5 font-semibold ${check.passed ? "text-ok" : "text-danger"}`}
                >
                  {check.passed ? "✓" : "✗"}
                </span>
                <span className="sr-only">{check.passed ? "Cumple: " : "No cumple: "}</span>
                {check.rule}
              </li>
            ))}
          </ul>
        </section>
      )}

      <AlertActions
        alert={alert}
        busy={busy}
        onApprove={onApprove}
        onReject={onReject}
        onKeep={onKeep}
        onRevert={onRevert}
      />
    </Card>
  );
}
