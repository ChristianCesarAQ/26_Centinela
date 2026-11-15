// Convierten las respuestas de la API al formato que ya usan las pantallas.
// La extensión .js en el import es para que también funcione con `node --test`.
import { SEGMENTS } from "../config/constants.js";

export function hostFromApi(item) {
  const quarantined = item.status === "quarantine";
  return {
    id: item.host_id,
    name: item.hostname || item.ip_address,
    ip: item.ip_address,
    // La API no informa los segmentos: se deducen del estado.
    segments: [quarantined ? SEGMENTS.quarantine : SEGMENTS.corp],
    status: quarantined ? "quarantined" : "normal",
    last_score: null,
    whitelisted: item.is_protected,
    active_alerts: item.active_alerts,
    last_seen: item.last_seen,
  };
}

export function alertFromApi(item, { hostsById = new Map(), actionsByAlert = new Map() } = {}) {
  const host = hostsById.get(item.host_id);
  const action = actionsByAlert.get(item.alert_id);
  const decision = item.decision ?? null;
  return {
    id: item.alert_id,
    host_ref: item.host_id,
    // Los componentes muestran host_id como nombre, igual que en los datos de ejemplo.
    host_id: host?.name ?? `host #${item.host_id}`,
    score: item.anomaly_score,
    status: item.status,
    detected_at: item.observed_at,
    decision,
    reasoning: decision?.reason ?? null,
    // La lista no trae estos campos: llegan con el detalle.
    features: null,
    retrieved_context: null,
    action_id: action?.action_id ?? null,
    containment_expires_at: action?.expires_at ?? null,
  };
}

export function alertDetailFromApi(detail, { hostsById, contextDoc } = {}) {
  const base = alertFromApi(detail, { hostsById });
  const analysis = detail.analyses?.[0] ?? null;
  const action = detail.actions?.find((item) => item.status === "executed") ?? null;
  return {
    ...base,
    features: detail.features,
    reasoning: analysis?.rationale ?? base.reasoning,
    confidence: analysis?.confidence ?? detail.decision?.confidence ?? null,
    context_doc_ids: analysis?.context_doc_ids ?? [],
    // El RAG entrega documentos completos, no fragmentos numerados.
    retrieved_context: contextDoc
      ? { text: contextDoc.text, source: { document_id: contextDoc.id, fragment_index: null } }
      : null,
    action_id: action?.action_id ?? null,
    containment_expires_at: action?.expires_at ?? null,
    history: detail.history,
    reviews: detail.reviews,
    audit_events: detail.audit_events,
  };
}