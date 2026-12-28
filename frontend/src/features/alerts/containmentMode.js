const AWAITING_CONTAINMENT = ["pending_approval", "approved"];

// Una contención activa conserva el modo con el que se ejecutó, aunque la configuración haya
// cambiado después. Las que están por ejecutarse dependen del modo vigente.
export function containmentNote(alert, simulatedMode) {
  if (alert.status === "contained") {
    if (alert.containment_simulated == null) return null;
    return alert.containment_simulated
      ? { kind: "simulated", text: "Contención simulada: el equipo sigue conectado a su red." }
      : { kind: "real", text: "Contención real: el equipo está en la red de cuarentena." };
  }
  if (!AWAITING_CONTAINMENT.includes(alert.status)) return null;
  if (simulatedMode == null) {
    return { kind: "unknown", text: "No se pudo comprobar si la contención es real o simulada." };
  }
  return simulatedMode
    ? { kind: "simulated", text: "Modo simulado: aprobar no desconectará el equipo." }
    : { kind: "real", text: "Contención real: al aprobar, el equipo pasa a la red de cuarentena." };
}
