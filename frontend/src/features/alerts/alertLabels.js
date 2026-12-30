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
  escalated: { label: "Requiere intervención", tone: "danger" },
  resolved: { label: "Atendida", tone: "ok" },
};

// Un estado desconocido se muestra sin traducir, para tolerar versiones más recientes del
// backend.
export function statusInfo(status) {
  return ALERT_STATUS[status] ?? { label: status, tone: "muted" };
}

// Una contención simulada no aísla el equipo, y su estado debe reflejarlo.
export function alertStatusInfo(alert) {
  const info = statusInfo(alert.status);
  return alert.status === "contained" && alert.containment_simulated
    ? { ...info, label: `${info.label} (simulada)` }
    : info;
}

export const DECISION_LABELS = {
  autonomous: "Contención autónoma",
  approval_required: "Requiere aprobación",
  log_only: "Solo registro",
  escalated: "Escalada: no admite contención automática",
  rejected: "Vetada por la política",
};

// La prioridad normal no se muestra: destacarla restaría visibilidad a las demás.
export const PRIORITY_LABELS = {
  high: { label: "Prioridad alta", tone: "warn" },
  critical: { label: "Prioridad crítica", tone: "danger" },
};

export const ORIGIN_LABELS = {
  registered: "Equipo interno",
  protected: "Equipo protegido",
  unregistered: "Equipo interno sin registrar",
  external: "Equipo externo",
};

// Centinela no ejecuta estas acciones: corresponden a la persona que atiende la alerta.
export const RECOMMENDED_ACTIONS = {
  protected:
    "Revisa el equipo cuanto antes: sus servicios, sus sesiones abiertas y los cambios recientes. Si está comprometido, retíralo de la red de forma controlada.",
  unregistered:
    "Localiza el equipo por su IP. Si es legítimo, añádelo al inventario; si no, desconéctalo de la red.",
  // Solo en alertas anteriores a la versión 2: ahora Centinela propone el bloqueo.
  external:
    "Bloquea la IP de origen en el firewall y comprueba qué servicios del destino están expuestos.",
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
  failed_connections: { label: "Conexiones fallidas" },
  syn_count: { label: "Paquetes SYN en 10 s" },
  syn_ack_ratio: { label: "Relación SYN / SYN-ACK" },
  pkt_count: { label: "Paquetes en 10 s" },
  mean_pkt_size: { label: "Tamaño medio de paquete", unit: " B" },
};
