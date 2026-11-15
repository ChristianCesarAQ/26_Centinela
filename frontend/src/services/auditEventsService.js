import { apiClient } from "../api/apiClient";

export async function getAuditEvents(options) {
  const result = await apiClient.auditEvents.list(options);
  if (!Array.isArray(result.items) || !Number.isInteger(result.total)) {
    throw new Error("La API devolvió una respuesta de bitácora inválida.");
  }
  return result;
}
