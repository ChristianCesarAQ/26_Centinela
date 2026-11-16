// [DEMO] Datos de ejemplo con la forma de `Alert` (ver docs/api-contract.md).
// Las fechas son relativas al momento de cargar la página, así la cuenta
// regresiva y el "hace X min" tienen sentido en cada demostración.
// document_id es el nombre del archivo en backend/knowledge/ sin extensión
// (es el id que usa Chroma); fragment_index es 0 porque aún no se fragmenta.

const now = Date.now();
const minutesAgo = (m) => new Date(now - m * 60 * 1000).toISOString();
const minutesFromNow = (m) => new Date(now + m * 60 * 1000).toISOString();

export const mockAlerts = [
  {
    id: "A-104",
    host_id: "client-a",
    score: 0.81,
    status: "pending_approval",
    detected_at: minutesAgo(2),
    features: {
      dst_ports_distinct: 1000,
      dst_ips_distinct: 1,
      syn_count: 2100,
      syn_ack_ratio: 84,
      pkt_count: 2140,
      mean_pkt_size: 58,
    },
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
    score: 0.91,
    status: "contained",
    detected_at: minutesAgo(14),
    features: {
      dst_ports_distinct: 1000,
      dst_ips_distinct: 1,
      syn_count: 3000,
      syn_ack_ratio: 112,
      pkt_count: 3020,
      mean_pkt_size: 54,
    },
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
    score: 0.32,
    status: "log_only",
    detected_at: minutesAgo(60),
    features: {
      dst_ports_distinct: 9,
      dst_ips_distinct: 2,
      syn_count: 40,
      syn_ack_ratio: 1.4,
      pkt_count: 310,
      mean_pkt_size: 420,
    },
    retrieved_context: null,
    reasoning: "Puntaje bajo el umbral de 0,40; se registra sin invocar al LLM.",
    policy_checks: [],
    containment_expires_at: null,
  },
];
