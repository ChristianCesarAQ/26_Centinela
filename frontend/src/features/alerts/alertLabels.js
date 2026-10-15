// Las clases se escriben completas porque Tailwind solo genera las que
// encuentra tal cual en el código.

export const ALERT_STATUS = {
  pending_approval: { label: "Requiere aprobación", tone: "warn" },
  contained: { label: "Contenida", tone: "danger" },
  log_only: { label: "Solo registro", tone: "muted" },
  rejected: { label: "Rechazada", tone: "muted" },
  reverted: { label: "Revertida", tone: "ok" },
};

// Color de la barra de puntaje según la banda (utils/scoring.js)
export const BAND_BAR_CLASS = {
  log: "bg-muted",
  confirm: "bg-warn",
  auto: "bg-danger",
};

// Claves que emite sensor/features.py
export const FEATURE_LABELS = {
  dst_ports_distinct: { label: "Puertos destino distintos" },
  dst_ips_distinct: { label: "IPs destino distintas" },
  syn_count: { label: "Paquetes SYN en 10 s" },
  syn_ack_ratio: { label: "Relación SYN / SYN-ACK" },
  pkt_count: { label: "Paquetes en 10 s" },
  mean_pkt_size: { label: "Tamaño medio de paquete", unit: " B" },
};
