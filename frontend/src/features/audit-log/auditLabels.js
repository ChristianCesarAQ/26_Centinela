export const EVENT_LABELS = {
  action_executed: "Contención ejecutada",
  action_failed: "Contención fallida",
  action_manually_released: "Contención liberada manualmente",
  action_release_failed: "Error al liberar la contención",
  action_released: "Contención revertida",
  action_ttl_disabled: "Vencimiento de contención desactivado",
  admin_bootstrapped: "Administrador inicial creado",
  alert_received: "Alerta recibida",
  alert_resolved: "Alerta atendida",
  analysis_failed: "Análisis fallido",
  analysis_retried: "Análisis reintentado",
  containment_lost: "Contención perdida: el equipo ya no estaba aislado",
  containment_retried: "Contención reintentada",
  auth_google_login: "Inicio de sesión con Google",
  auth_google_registered: "Registro con Google",
  auth_login: "Inicio de sesión",
  auth_login_failed: "Intento de inicio de sesión fallido",
  auth_logout: "Cierre de sesión",
  decision_approved: "Decisión aprobada",
  decision_rejected: "Decisión rechazada",
  policy_decision_recorded: "Decisión de política registrada",
  user_registered: "Usuario registrado",
};

export const ENTITY_LABELS = {
  action: "Contención",
  alert: "Alerta",
  user: "Usuario",
};

// Un tipo sin traducción se muestra legible, para tolerar versiones más recientes del backend.
export function auditLabel(labels, type) {
  return labels[type] ?? type.replaceAll("_", " ");
}

export function sortedOptions(labels) {
  return Object.entries(labels).sort(([, a], [, b]) => a.localeCompare(b, "es"));
}
