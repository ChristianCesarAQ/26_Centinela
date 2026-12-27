import { ORIGIN_LABELS, PRIORITY_LABELS, statusInfo } from "./alertLabels.js";

function normalizeSearchText(value) {
  return String(value)
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase();
}

export function filterAlerts(alerts, query, selectedStatus = "all") {
  const normalizedQuery = normalizeSearchText(query.trim());
  return alerts.filter((alert) => {
    if (selectedStatus !== "all" && alert.status !== selectedStatus) return false;
    if (!normalizedQuery) return true;

    const featureFields = Object.entries(alert.features ?? {}).flatMap(([key, value]) => [
      key,
      value,
    ]);
    const searchableText = [
      alert.host_id,
      alert.source_host,
      alert.source_ip,
      PRIORITY_LABELS[alert.priority]?.label,
      ORIGIN_LABELS[alert.origin_kind],
      alert.host_ref,
      alert.id,
      alert.status,
      statusInfo(alert.status).label,
      alert.score,
      alert.reasoning,
      alert.decision?.decision_type,
      alert.decision?.reason,
      ...featureFields,
    ]
      .filter((value) => value != null)
      .join(" ")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLocaleLowerCase();
    return searchableText.includes(normalizedQuery);
  });
}
