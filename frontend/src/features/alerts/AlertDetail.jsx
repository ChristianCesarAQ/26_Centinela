import { Check, X } from "@phosphor-icons/react";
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
  alertStatusInfo,
  DECISION_LABELS,
  FEATURE_LABELS,
  ORIGIN_LABELS,
  PRIORITY_LABELS,
  RECOMMENDED_ACTIONS,
} from "./alertLabels";
import { ContainmentNote } from "./ContainmentNote";
import { ScoreScale } from "./ScoreScale";

const evidenceClass = "mb-3 rounded-md bg-surface-2 px-3 py-2.5 text-sm";

const NO_DECISION = "La política no registró una decisión para esta alerta.";
const PENDING_DECISION = {
  received: "Todavía no hay decisión: la alerta está en la cola de análisis.",
  analysis_failed: "No hay decisión porque el análisis no pudo completarse.",
};

function UnusualActivity({ features, usualMax }) {
  const values = unusualValues(features, usualMax);
  if (values === null) return null;
  return (
    <section className="mt-4 text-sm">
      <h3 className="mb-1 font-semibold">Por qué se alertó</h3>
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
    </section>
  );
}

export function AlertDetail({
  alert,
  busy,
  simulatedMode,
  onApprove,
  onReject,
  onKeep,
  onRevert,
  onRetry,
  onContain,
  onResolve,
}) {
  const status = alertStatusInfo(alert);
  const priority = PRIORITY_LABELS[alert.priority];
  const recommendation =
    alert.status === "escalated" ? RECOMMENDED_ACTIONS[alert.origin_kind] : null;
  const context = alert.retrieved_context;
  const decision = alert.decision;
  const policyChecks = alert.policy_checks ?? [];
  // Sin análisis, la API devuelve como razonamiento el motivo de la decisión, ya visible arriba.
  const reasoning = alert.reasoning === decision?.reason ? null : alert.reasoning;
  // Un intento fallido no es definitivo mientras la alerta siga en la cola.
  const analysisErrors = alert.analysis_errors?.length
    ? alert.analysis_errors
    : [alert.failure_reason].filter(Boolean);

  return (
    <Card className="p-4 md:p-5">
      <h2 className="text-lg font-semibold">{alert.source_host ?? "Origen no disponible"}</h2>
      <p className="mb-2 text-sm text-muted">
        {formatRelativeTime(alert.detected_at)}, alerta{" "}
        <span className="font-mono text-xs">{formatAlertId(alert.id)}</span>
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

      <UnusualActivity features={alert.features} usualMax={alert.usual_max} />

      <section className="mt-4 rounded-lg border border-line p-4">
        <h3 className="mb-1 text-sm font-semibold">Decisión</h3>
        {decision ? (
          <>
            <p className="text-sm">
              <b>{DECISION_LABELS[decision.decision_type] ?? decision.decision_type}</b>
              {alert.confidence != null && (
                <span className="text-muted">
                  {" "}
                  (confianza del análisis: {formatScore(alert.confidence)})
                </span>
              )}
            </p>
            <p className="max-w-[75ch] text-sm text-muted">{decision.reason}</p>
            {alert.blocks_ip && (
              <p className="mt-2 text-sm">
                <span className="text-muted">Dirección que se bloquea: </span>
                <span className="font-mono text-xs">{alert.source_ip}</span>
              </p>
            )}
            {alert.action_host && (
              <p className="mt-2 text-sm">
                <span className="text-muted">Equipo que se aísla: </span>
                {alert.action_host}
              </p>
            )}
            {recommendation && (
              <p className="mt-2 max-w-[75ch] text-sm">
                <b>Qué hacer: </b>
                {recommendation}
              </p>
            )}
          </>
        ) : (
          <p className="text-sm text-muted">{PENDING_DECISION[alert.status] ?? NO_DECISION}</p>
        )}
        {!decision && policyChecks.length > 0 && (
          <ul className="mt-2">
            {policyChecks.map((check) => {
              const Icon = check.passed ? Check : X;
              return (
                <li key={check.rule} className="flex items-center gap-2 py-1 text-sm">
                  <Icon
                    size={15}
                    weight="bold"
                    className={check.passed ? "text-ok" : "text-danger"}
                    aria-hidden="true"
                  />
                  <span>
                    <span className="sr-only">{check.passed ? "Cumple: " : "No cumple: "}</span>
                    {check.rule}
                  </span>
                </li>
              );
            })}
          </ul>
        )}
        <ContainmentNote alert={alert} simulatedMode={simulatedMode} />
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
      </section>

      {alert.status === "analysis_failed" && analysisErrors.length > 0 && (
        <section role="status" className="mt-6 text-sm text-danger">
          <h3 className="mb-1 font-semibold">Detalle del fallo</h3>
          <ul className="list-disc pl-5">
            {analysisErrors.map((error, index) => (
              <li key={`${index}-${error}`}>{error}</li>
            ))}
          </ul>
        </section>
      )}

      {reasoning && (
        <section className="mt-6">
          <h3 className="mb-1 text-sm font-semibold">Razonamiento del análisis</h3>
          <p className="max-w-[75ch] text-sm">{reasoning}</p>
        </section>
      )}

      <section className="mt-6">
        <h3 className="text-sm font-semibold">Score de anomalía</h3>
        <ScoreScale score={alert.score} />
      </section>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <section>
          <h3 className="mb-1 text-sm font-semibold">Actividad medida</h3>
          <p className="mb-2 text-xs text-muted">
            Iniciada por el origen, hacia todos sus destinos.
          </p>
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
          <h3 className="mb-1 text-sm font-semibold">Antecedente consultado</h3>
          <p className="mb-2 text-xs text-muted">
            Procede de la base de conocimiento; no es una medición de esta alerta.
          </p>
          {context ? (
            <>
              <div
                tabIndex={0}
                role="region"
                aria-label="Texto del antecedente"
                className={`${evidenceClass} max-h-64 overflow-y-auto whitespace-pre-wrap focus-visible:outline-2 focus-visible:outline-accent`}
              >
                {context.text}
              </div>
              <p className="-mt-1.5 text-[13px] text-muted">
                Fuente: <span className="font-mono">{context.source.document_id}</span>
                {context.source.fragment_index != null &&
                  `, fragmento ${context.source.fragment_index + 1}`}
              </p>
            </>
          ) : (
            <p className="text-sm text-muted">
              No se encontró ningún antecedente relevante para esta alerta.
            </p>
          )}
        </section>
      </div>
    </Card>
  );
}
