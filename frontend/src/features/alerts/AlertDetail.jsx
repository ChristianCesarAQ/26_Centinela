import { Card } from "../../components/ui/Card";
import { Chip } from "../../components/ui/Chip";
import {
  formatAlertId,
  formatNumber,
  formatRelativeTime,
  formatScore,
} from "../../utils/format";
import { AlertActions } from "./AlertActions";
import { unusualValues } from "./alertExplanation";
import {
  DECISION_LABELS,
  FEATURE_LABELS,
  ORIGIN_LABELS,
  PRIORITY_LABELS,
  RECOMMENDED_ACTIONS,
  statusInfo,
} from "./alertLabels";
import { ScoreScale } from "./ScoreScale";

const evidenceClass = "mb-3 rounded-md bg-surface-2 px-3 py-2.5 text-sm";

function UnusualActivity({ features, usualMax }) {
  const values = unusualValues(features, usualMax);
  if (values === null) return null;
  return (
    <div className={evidenceClass}>
      <p className="font-semibold">Por qué se alertó</p>
      {values.length > 0 ? (
        <ul className="list-disc pl-5">
          {values.map(({ key, observed, label, usual }) => (
            <li key={key}>
              {formatNumber(observed)} {label}; lo habitual es{" "}
              {usual === 0 ? "0" : `hasta ${formatNumber(usual)}`}
            </li>
          ))}
        </ul>
      ) : (
        <p>Ningún valor destaca por separado: lo inusual es su combinación.</p>
      )}
    </div>
  );
}

export function AlertDetail({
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
  const status = statusInfo(alert.status);
  const priority = PRIORITY_LABELS[alert.priority];
  const recommendation =
    alert.status === "escalated" ? RECOMMENDED_ACTIONS[alert.origin_kind] : null;
  const context = alert.retrieved_context;
  const decision = alert.decision;
  const policyChecks = alert.policy_checks ?? [];
  const reasoning =
    alert.reasoning ??
    (alert.status === "received"
      ? "La alerta está en la cola de análisis."
      : alert.status === "analysis_failed"
        ? "El análisis con IA no pudo completarse."
        : "No hay razonamiento disponible para esta alerta.");
  // Un intento fallido no es definitivo mientras la alerta siga en la cola.
  const analysisErrors = alert.analysis_errors?.length
    ? alert.analysis_errors
    : [alert.failure_reason].filter(Boolean);

  return (
    <Card className="p-5">
      <h2 className="text-lg font-semibold">{alert.source_host ?? "Origen no disponible"}</h2>
      <p className="mb-2 text-sm text-muted">
        {formatAlertId(alert.id)}, {formatRelativeTime(alert.detected_at)}
      </p>
      <p className="text-sm">
        <span className="text-muted">Origen: </span>
        {ORIGIN_LABELS[alert.origin_kind] ?? "Sin clasificar"}
        {alert.source_ip && (
          <span className="ml-1 font-mono text-xs text-muted">({alert.source_ip})</span>
        )}
      </p>
      <p className="mb-2 text-sm">
        <span className="text-muted">Destino principal: </span>
        {alert.host_id}
      </p>
      <div className="flex flex-wrap gap-1.5">
        <Chip tone={status.tone}>{status.label}</Chip>
        {priority && <Chip tone={priority.tone}>{priority.label}</Chip>}
      </div>

      <ScoreScale score={alert.score} />

      <div className="grid gap-5 md:grid-cols-2">
        <section>
          <h3 className="mb-2 text-sm font-semibold">Qué se observó</h3>
          <p className="mb-2 text-xs text-muted">
            Actividad iniciada por el origen, hacia todos sus destinos.
          </p>
          <UnusualActivity features={alert.features} usualMax={alert.usual_max} />
          <dl>
            {Object.entries(alert.features ?? {}).map(([key, value]) => {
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
          <p className="mb-2 text-xs text-muted">
            Es un antecedente de la base de conocimiento, no una medición de esta alerta.
          </p>
          {context ? (
            <>
              <div className={`${evidenceClass} max-h-64 overflow-y-auto whitespace-pre-wrap`}>
                {context.text}
              </div>
              <p className="-mt-1.5 mb-3 text-[13px] text-muted">
                Fuente: <span className="font-mono">{context.source.document_id}</span>
                {context.source.fragment_index != null &&
                  `, fragmento ${context.source.fragment_index + 1}`}
              </p>
            </>
          ) : (
            <div className={`${evidenceClass} text-muted`}>
              El RAG no encontró contexto relevante para esta alerta.
            </div>
          )}

          <h3 className="mb-2 text-sm font-semibold">Razonamiento</h3>
          <div className={evidenceClass}>{reasoning}</div>
          {alert.status === "analysis_failed" && analysisErrors.length > 0 && (
            <div role="status" className={`${evidenceClass} text-danger`}>
              <p className="font-semibold">Detalle del fallo</p>
              <ul className="list-disc pl-5">
                {analysisErrors.map((error, index) => (
                  <li key={`${index}-${error}`}>{error}</li>
                ))}
              </ul>
            </div>
          )}
        </section>
      </div>

      {decision && (
        <section className="mt-3.5">
          <h3 className="mb-2 text-sm font-semibold">Decisión de política</h3>
          <p className="mb-1 text-sm">
            <span className="text-muted">Equipo objetivo de la acción: </span>
            {alert.action_host ?? "Ninguno"}
          </p>
          <p className="text-sm">
            <b>{DECISION_LABELS[decision.decision_type] ?? decision.decision_type}</b>
            {alert.confidence != null && (
              <span className="text-muted"> · confianza {formatScore(alert.confidence)}</span>
            )}
          </p>
          <p className="text-sm text-muted">{decision.reason}</p>
          {recommendation && (
            <p className="mt-2 text-sm">
              <b>Qué hacer: </b>
              {recommendation}
            </p>
          )}
        </section>
      )}

      {!decision && policyChecks.length > 0 && (
        <section className="mt-3.5">
          <h3 className="mb-2 text-sm font-semibold">Revisión de políticas</h3>
          <ul>
            {policyChecks.map((check) => (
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
        onRetry={onRetry}
        onContain={onContain}
        onResolve={onResolve}
      />
    </Card>
  );
}