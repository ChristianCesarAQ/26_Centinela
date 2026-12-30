const AWAITING_CONTAINMENT = ["pending_approval", "approved"];

const HOST_TEXTS = {
  containedSimulated: "Contención simulada: el equipo sigue conectado a su red.",
  containedReal: "Contención real: el equipo está en la red de cuarentena.",
  pendingSimulated: "Modo simulado: aprobar no desconectará el equipo.",
  pendingReal: "Contención real: al aprobar, el equipo pasa a la red de cuarentena.",
};

const ADDRESS_TEXTS = {
  containedSimulated: "Contención simulada: la dirección no está bloqueada.",
  containedReal: "Contención real: el firewall descarta el tráfico de esta dirección.",
  pendingSimulated: "Modo simulado: aprobar no bloqueará la dirección.",
  pendingReal: "Contención real: al aprobar, el firewall bloquea esta dirección.",
};

// Una contención activa conserva el modo con el que se ejecutó, aunque la configuración haya
// cambiado después. Las que están por ejecutarse dependen del modo vigente.
export function containmentNote(alert, simulatedMode) {
  const texts = alert.blocks_ip ? ADDRESS_TEXTS : HOST_TEXTS;
  if (alert.status === "contained") {
    if (alert.containment_simulated == null) return null;
    return alert.containment_simulated
      ? { kind: "simulated", text: texts.containedSimulated }
      : { kind: "real", text: texts.containedReal };
  }
  if (!AWAITING_CONTAINMENT.includes(alert.status)) return null;
  if (simulatedMode == null) {
    return { kind: "unknown", text: "No se pudo comprobar si la contención es real o simulada." };
  }
  return simulatedMode
    ? { kind: "simulated", text: texts.pendingSimulated }
    : { kind: "real", text: texts.pendingReal };
}
