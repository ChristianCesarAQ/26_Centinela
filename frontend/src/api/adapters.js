// Traducen las respuestas de la API al modelo de la interfaz, de modo que un cambio en el
// contrato del backend se resuelva aquí y no en cada componente.
export function hostFromApi(item) {
  const quarantined = item.status === "quarantine";
  return {
    id: item.host_id,
    name: item.hostname || item.ip_address,
    ip: item.ip_address,
    status: quarantined ? "quarantined" : item.status,
    containmentSimulated: item.containment_simulated ?? null,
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
    // En la API, host_id identifica al destino principal, no al origen de la actividad.
    host_id: item.target_hostname ?? item.target_ip ?? host?.name ?? `host #${item.host_id}`,
    source_ip: item.source_ip ?? null,
    source_host: item.source_hostname ?? item.source_ip ?? null,
    origin_kind: item.origin_kind ?? null,
    priority: item.priority ?? "normal",
    // Un origen externo no es un equipo del inventario: se bloquea su dirección.
    blocks_ip: decision?.proposed_action === "block_ip",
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
    // El listado omite estos campos; los aporta el detalle de la alerta.
    features: null,
    retrieved_context: null,
    action_id: action?.action_id ?? null,
    containment_expires_at: action?.expires_at ?? null,
    containment_simulated: action?.simulated ?? null,
  };
}

export function alertDetailFromApi(detail, { hostsById, contextDoc } = {}) {
  const base = alertFromApi(detail, { hostsById });
  const analysis = detail.analyses?.[0] ?? null;
  const action = detail.actions?.find((item) => item.status === "executed") ?? null;
  return {
    ...base,
    features: detail.features,
    usual_max: detail.usual_max ?? null,
    reasoning: analysis?.rationale ?? base.reasoning,
    analysis_status: analysis?.status ?? null,
    analysis_errors: analysis?.errors ?? [],
    failure_reason:
      detail.history?.find((item) => item.new_status === "analysis_failed")?.reason ?? null,
    confidence: analysis?.confidence ?? detail.decision?.confidence ?? null,
    context_doc_ids: analysis?.context_doc_ids ?? [],
    // El RAG devuelve documentos completos, por lo que no existe un índice de fragmento.
    retrieved_context: contextDoc
      ? { text: contextDoc.text, source: { document_id: contextDoc.id, fragment_index: null } }
      : null,
    action_id: action?.action_id ?? null,
    containment_expires_at: action?.expires_at ?? null,
    containment_simulated: action?.simulated ?? null,
    history: detail.history,
    reviews: detail.reviews,
    audit_events: detail.audit_events,
  };
}