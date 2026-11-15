// Valores fijos del panel. Se centralizan aquí para no repetirlos
// en cada componente y cambiarlos en un solo lugar.

// Umbrales de decisión del agente (tres bandas de confianza del dossier):
//   score < confirm            -> solo se registra
//   confirm <= score < auto    -> se propone al administrador
//   score >= auto              -> contención automática
export const SCORE_THRESHOLDS = { confirm: 0.6, auto: 0.85 };

// Tiempo tras el cual una contención se revierte sola (30 min)
export const CONTAINMENT_TTL_SECONDS = 30 * 60;

// Cada cuánto se vuelve a pedir la lista de alertas (el contrato propone ~5 s)
export const ALERTS_POLL_INTERVAL_MS = 5000;
export const HOSTS_POLL_INTERVAL_MS = 10000;

// Nombres de los segmentos de red del laboratorio
export const SEGMENTS = {
  corp: "vlan-corp",
  mgmt: "vlan-mgmt",
  quarantine: "vlan-quarantine",
};

// VITE_USE_MOCK=true usa datos de ejemplo en alertas y hosts.
// El inicio de sesión siempre va al backend.
export const USE_MOCK = import.meta.env?.VITE_USE_MOCK === "true";
export const USE_MOCK_ALERTS = USE_MOCK;
export const USE_MOCK_HOSTS = USE_MOCK;