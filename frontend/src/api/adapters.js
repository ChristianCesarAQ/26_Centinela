// Convierten las respuestas de la API al formato que ya usan las pantallas.
export function hostFromApi(item) {
  const quarantined = item.status === "quarantine";
  return {
    id: item.host_id,
    name: item.hostname || item.ip_address,
    ip: item.ip_address,
    status: quarantined ? "quarantined" : item.status,
    protected: item.is_protected,
    registered: item.is_registered,
    activeAlerts: item.active_alerts,
    lastSeen: item.last_seen,
  };
}

export function alertFromApi(item, { hostsById = new Map(), actionsByAlert = new Map() } = {}) {
  const host = hostsById.get(item.host_id);
  const action = actionsByAlert.get(item.alert_id);
  const decision = item.decision ?? null;
  const actionHostId = decision?.action_host_id ?? null;
  const actionHost = actionHostId == null ? null : hostsById.get(actionHostId);
  return {
    id: item.alert_id,
    host_ref: item.host_id,
    // host_id is the affected endpoint; the source is shown separately.
    host_id: host?.name ?? `host #${item.host_id}`,
    source_ip: item.source_ip ?? null,
    source_host: item.source_hostname ?? item.source_ip ?? null,
    action_host_id: actionHostId,
    action_host:
      decision?.action_host_name ??
      actionHost?.name ??
      (actionHostId == null ? null : `host #${actionHostId}`),
    score: item.anomaly_score,
    status: item.status,
    is_read: item.is_read ?? false,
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
    analysis_status: analysis?.status ?? null,
    analysis_errors: analysis?.errors ?? [],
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