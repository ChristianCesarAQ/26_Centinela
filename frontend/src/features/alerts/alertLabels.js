export const ALERT_STATUS = {
  received: { label: "En análisis", tone: "muted" },
  pending_approval: { label: "Requiere aprobación", tone: "warn" },
  approved: { label: "Aprobada", tone: "warn" },
  contained: { label: "Contenida", tone: "danger" },
  logged: { label: "Solo registro", tone: "muted" },
  log_only: { label: "Solo registro", tone: "muted" },
  analysis_failed: { label: "Análisis fallido", tone: "danger" },
  rejected: { label: "Rechazada", tone: "muted" },
  reverted: { label: "Revertida", tone: "ok" },
};

// Un estado desconocido se muestra sin traducir, para tolerar versiones más recientes del
// backend.
export function statusInfo(status) {
  return ALERT_STATUS[status] ?? { label: status, tone: "muted" };
}

export const DECISION_LABELS = {
  autonomous: "Contención autónoma",
  approval_required: "Requiere aprobación",
  log_only: "Solo registro",
  rejected: "Vetada por la política",
};

// Tailwind solo genera las clases que aparecen completas en el código; no deben componerse
// de forma dinámica.
export const BAND_BAR_CLASS = {
  log: "bg-muted",
  confirm: "bg-warn",
  auto: "bg-danger",
};

// Las claves deben coincidir con los atributos que emite sensor/features.py.
export const FEATURE_LABELS = {
  dst_ports_distinct: { label: "Puertos destino distintos" },
  dst_ips_distinct: { label: "IPs destino distintas" },
  syn_count: { label: "Paquetes SYN en 10 s" },
  syn_ack_ratio: { label: "Relación SYN / SYN-ACK" },
  pkt_count: { label: "Paquetes en 10 s" },
  mean_pkt_size: { label: "Tamaño medio de paquete", unit: " B" },
};
