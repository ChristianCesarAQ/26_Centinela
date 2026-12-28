// Hosts ficticios para el modo de demostración; las direcciones no corresponden al
// laboratorio.
//   ip           "host" identifica al equipo anfitrión, que comparte su red
//   status       "normal" | "quarantined"
//   last_score   último score de anomalía, entre 0 y 1
//   whitelisted  el host está protegido y nunca se aísla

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
    containmentSimulated: true,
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
    id: "frontend",
    name: "frontend",
    ip: "172.18.0.3",
    segments: ["vlan-mgmt"],
    status: "normal",
    last_score: 0,
    whitelisted: true,
  },
];