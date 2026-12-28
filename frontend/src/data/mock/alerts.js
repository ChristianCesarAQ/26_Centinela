// Alertas ficticias para el modo de demostración, con el modelo que usa la interfaz (ver
// api/adapters.js). Las fechas son relativas a la carga de la página para que las cuentas
// regresivas resulten coherentes. document_id corresponde a un documento de
// backend/knowledge/.

const now = Date.now();
const minutesAgo = (m) => new Date(now - m * 60 * 1000).toISOString();
const minutesFromNow = (m) => new Date(now + m * 60 * 1000).toISOString();

export const mockAlerts = [
  {
    id: "A-105",
    host_id: "client-c",
    source_host: "backend",
    source_ip: "172.30.0.2",
    origin_kind: "protected",
    priority: "critical",
    score: 0.76,
    status: "escalated",
    detected_at: minutesAgo(1),
    features: {
      dst_ports_distinct: 240,
      dst_ips_distinct: 3,
      failed_connections: 238,
      syn_count: 260,
      syn_ack_ratio: 260,
      pkt_count: 275,
      mean_pkt_size: 60,
    },
    usual_max: { dst_ports_distinct: 4, dst_ips_distinct: 13, failed_connections: 0 },
    retrieved_context: {
      text: "Política de contención, sección 2: los hosts protegidos nunca se aíslan, aunque la confianza sea alta.",
      source: { document_id: "politica_contencion", fragment_index: 0 },
    },
    reasoning: "El backend está sondeando cientos de puertos, algo ajeno a su función.",
    decision: {
      decision_type: "escalated",
      reason:
        "El origen es un equipo protegido y nunca se aísla; podría estar comprometido y requiere intervención inmediata",
    },
    policy_checks: [],
    containment_expires_at: null,
  },
  {
    id: "A-104",
    host_id: "client-b",
    source_host: "client-a",
    source_ip: "172.30.0.11",
    origin_kind: "registered",
    priority: "normal",
    score: 0.81,
    status: "pending_approval",
    detected_at: minutesAgo(2),
    features: {
      dst_ports_distinct: 1000,
      dst_ips_distinct: 1,
      failed_connections: 975,
      syn_count: 2100,
      syn_ack_ratio: 84,
      pkt_count: 2140,
      mean_pkt_size: 58,
    },
    usual_max: { dst_ports_distinct: 4, dst_ips_distinct: 13, failed_connections: 0 },
    retrieved_context: {
      text: "Incidente_001 (2026-09-20): un host contactó 152 puertos distintos en 10 s con SYN y sin SYN-ACK. Se confirmó como escaneo con nmap y se aisló 30 minutos en vlan-quarantine.",
      source: { document_id: "Incidente_001", fragment_index: 0 },
    },
    reasoning:
      "El patrón coincide con un escaneo TCP SYN de todo el rango de puertos. Aunque el puntaje supera el umbral alto de 0,70, la política requiere confirmación humana antes de aislar.",
    policy_checks: [
      { rule: "Host fuera de la lista blanca", passed: true },
      { rule: "Acciones esta hora: 1 de 3", passed: true },
      { rule: "Acción reversible, vuelve sola en 30 min", passed: true },
    ],
    containment_expires_at: null,
  },
  {
    id: "A-103",
    host_id: "client-b",
    source_host: "attacker",
    source_ip: "172.30.0.66",
    origin_kind: "registered",
    priority: "normal",
    score: 0.91,
    status: "contained",
    containment_simulated: true,
    detected_at: minutesAgo(14),
    features: {
      dst_ports_distinct: 1000,
      dst_ips_distinct: 1,
      failed_connections: 973,
      syn_count: 3000,
      syn_ack_ratio: 112,
      pkt_count: 3020,
      mean_pkt_size: 54,
    },
    usual_max: { dst_ports_distinct: 4, dst_ips_distinct: 13, failed_connections: 0 },
    retrieved_context: {
      text: "Política de contención, sección 4: con score alto se puede aislar de forma autónoma si el host no está en la lista protegida y no se superó el límite de acciones por hora.",
      source: { document_id: "politica_contencion", fragment_index: 0 },
    },
    reasoning:
      "Puntaje sobre 0,85 y política de contención automática aplicable. Se movió a vlan-quarantine.",
    policy_checks: [
      { rule: "Host fuera de la lista blanca", passed: true },
      { rule: "Acciones esta hora: 1 de 3", passed: true },
      { rule: "Acción reversible, vuelve sola en 30 min", passed: true },
    ],
    containment_expires_at: minutesFromNow(16),
  },
  {
    id: "A-102",
    host_id: "client-a",
    source_host: "client-c",
    source_ip: "172.30.0.13",
    origin_kind: "registered",
    priority: "normal",
    score: 0.32,
    status: "log_only",
    detected_at: minutesAgo(60),
    features: {
      dst_ports_distinct: 9,
      dst_ips_distinct: 2,
      failed_connections: 3,
      syn_count: 40,
      syn_ack_ratio: 1.4,
      pkt_count: 310,
      mean_pkt_size: 420,
    },
    usual_max: { dst_ports_distinct: 4, dst_ips_distinct: 13, failed_connections: 0 },
    retrieved_context: null,
    reasoning: "Puntaje bajo el umbral de 0,40; se registra sin invocar al LLM.",
    policy_checks: [],
    containment_expires_at: null,
  },
];
