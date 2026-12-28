// Umbrales con los que el panel representa el score. Deben coincidir con
// medium_score_min y high_score_min de PolicyConfig, que es quien decide.
export const SCORE_THRESHOLDS = { confirm: 0.4, auto: 0.7 };

// Duración de una contención cuando la decisión no indica su propio TTL.
export const CONTAINMENT_TTL_SECONDS = 30 * 60;

// Las alertas se consultan con más frecuencia que los hosts porque requieren reacción.
export const ALERTS_POLL_INTERVAL_MS = 5000;
export const HOSTS_POLL_INTERVAL_MS = 10000;

// Redes definidas en docker-compose.yml.
export const SEGMENTS = {
  corp: "vlan-corp",
  mgmt: "vlan-mgmt",
  quarantine: "vlan-quarantine",
};

// VITE_USE_MOCK=true sustituye alertas y hosts por datos de ejemplo. La autenticación
// siempre se realiza contra el backend.
export const USE_MOCK = import.meta.env?.VITE_USE_MOCK === "true";
export const USE_MOCK_ALERTS = USE_MOCK;
export const USE_MOCK_HOSTS = USE_MOCK;

export const REPOSITORY_URL = "https://github.com/ChristianCesarAQ/26_Centinela";
