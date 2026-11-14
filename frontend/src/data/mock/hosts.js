// [DEMO] Datos de ejemplo.
// Campos:
//   id           identificador único del host
//   name         nombre del contenedor
//   ip           dirección IP ("host" si es el equipo anfitrión)
//   segments     redes en las que está conectado
//   status       "normal" | "quarantined"
//   last_score   último puntaje de anomalía (0 a 1)
//   whitelisted  true si está en la lista blanca (nunca se aísla)

export const mockHosts = [
  {
    id: "client-a",
    name: "client-a",
    ip: "172.18.0.5",
    segments: ["vlan-corp"],
    status: "normal",
    last_score: 0.18,
    whitelisted: false,
  },
  {
    id: "client-b",
    name: "client-b",
    ip: "172.18.0.6",
    segments: ["vlan-quarantine"],
    status: "quarantined",
    last_score: 0.91,
    whitelisted: false,
  },
  {
    id: "backend",
    name: "backend",
    ip: "172.18.0.2",
    segments: ["vlan-corp", "vlan-mgmt"],
    status: "normal",
    last_score: 0.05,
    whitelisted: true,
  },
  {
    id: "sensor",
    name: "sensor",
    ip: "host",
    segments: ["bridge br-vlancorp"],
    status: "normal",
    last_score: 0,
    whitelisted: true,
  },
  {
    
    // Esta IP es inventada solo para la demostración.
    id: "frontend",
    name: "frontend",
    ip: "172.18.0.3",
    segments: ["vlan-mgmt"],
    status: "normal",
    last_score: 0,
    whitelisted: true,
  },
];