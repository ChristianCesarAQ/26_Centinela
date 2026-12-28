import { apiClient } from "../api/apiClient";
import { alertDetailFromApi, alertFromApi } from "../api/adapters";
import { CONTAINMENT_TTL_SECONDS, USE_MOCK_ALERTS } from "../config/constants";
import { mockAlerts } from "../data/mock/alerts";
import { fetchAllHosts, setMockHostStatus } from "./hostsService";

const LIST_PAGE_SIZE = 100;

// Estado del modo de demostración. Reside en memoria y se restablece al recargar.
let mockState = structuredClone(mockAlerts);

const fakeLatency = () => new Promise((resolve) => setTimeout(resolve, 200));

// Reproduce en el modo de demostración la reversión por TTL que ejecuta el backend.
function expireContainments() {
  const now = Date.now();
  for (const alert of mockState) {
    if (
      alert.status === "contained" &&
      alert.containment_expires_at &&
      new Date(alert.containment_expires_at).getTime() <= now
    ) {
      alert.status = "reverted";
      alert.containment_expires_at = null;
      setMockHostStatus(alert.host_id, "normal");
    }
  }
}

function findAlert(id) {
  const alert = mockState.find((a) => a.id === id);
  if (!alert) throw new Error("Alerta no encontrada");
  return alert;
}

function requireStatus(alert, status) {
  if (alert.status !== status) {
    throw new Error("La alerta ya no admite esta acción");
  }
}

function requireAction(actionId) {
  if (!actionId) throw new Error("La alerta no tiene una contención activa");
}

export async function getAlerts() {
  if (USE_MOCK_ALERTS) {
    await fakeLatency();
    expireContainments();
    return structuredClone(mockState);
  }
  const [page, hosts, actions] = await Promise.all([
    apiClient.alerts.list({ page: 1, pageSize: LIST_PAGE_SIZE }),
    fetchAllHosts(),
    apiClient.actions.list({ page: 1, pageSize: LIST_PAGE_SIZE, status: "executed" }),
  ]);
  const hostsById = new Map(hosts.map((host) => [host.id, host]));
  const actionsByAlert = new Map(actions.items.map((action) => [action.alert_id, action]));
  return page.items.map((item) => alertFromApi(item, { hostsById, actionsByAlert }));
}

export async function getUnreadAlertsCount() {
  if (USE_MOCK_ALERTS) {
    await fakeLatency();
    return mockState.filter((alert) => !alert.is_read).length;
  }
  const result = await apiClient.alerts.unreadCount();
  return result.count;
}

export async function markAlertRead(id, { csrfToken } = {}) {
  if (USE_MOCK_ALERTS) {
    await fakeLatency();
    findAlert(id).is_read = true;
    return;
  }
  await apiClient.alerts.markRead(id, csrfToken);
}

export async function getAlertDetail(id) {
  if (USE_MOCK_ALERTS) {
    await fakeLatency();
    expireContainments();
    return structuredClone(findAlert(id));
  }
  const detail = await apiClient.alerts.get(id);
  const docId = detail.analyses?.[0]?.context_doc_ids?.[0];
  const [hosts, contextDoc] = await Promise.all([
    fetchAllHosts(),
    docId ? apiClient.knowledge.documents.get(docId).catch(() => null) : null,
  ]);
  const hostsById = new Map(hosts.map((host) => [host.id, host]));
  return alertDetailFromApi(detail, { hostsById, contextDoc });
}

export async function approveAlert(id, { csrfToken } = {}) {
  if (USE_MOCK_ALERTS) {
    await fakeLatency();
    expireContainments();
    const alert = findAlert(id);
    requireStatus(alert, "pending_approval");
    alert.status = "contained";
    alert.containment_expires_at = new Date(
      Date.now() + CONTAINMENT_TTL_SECONDS * 1000,
    ).toISOString();
    alert.containment_simulated = true;
    setMockHostStatus(alert.host_id, "quarantined");
    return structuredClone(alert);
  }
  await apiClient.alerts.approve(id, null, csrfToken);
  return getAlertDetail(id);
}

export async function rejectAlert(id, { csrfToken } = {}) {
  if (USE_MOCK_ALERTS) {
    await fakeLatency();
    expireContainments();
    const alert = findAlert(id);
    requireStatus(alert, "pending_approval");
    alert.status = "rejected";
    return structuredClone(alert);
  }
  await apiClient.alerts.reject(id, null, csrfToken);
  return getAlertDetail(id);
}

export async function containAlert(id, { csrfToken } = {}) {
  if (USE_MOCK_ALERTS) {
    await fakeLatency();
    const alert = findAlert(id);
    requireStatus(alert, "approved");
    alert.status = "contained";
    alert.containment_simulated = true;
    return structuredClone(alert);
  }
  await apiClient.alerts.contain(id, csrfToken);
  return getAlertDetail(id);
}

export async function resolveAlert(id, { csrfToken } = {}) {
  if (USE_MOCK_ALERTS) {
    await fakeLatency();
    const alert = findAlert(id);
    requireStatus(alert, "escalated");
    alert.status = "resolved";
    return structuredClone(alert);
  }
  await apiClient.alerts.resolve(id, csrfToken);
  return getAlertDetail(id);
}

export async function retryAlert(id, { csrfToken } = {}) {
  if (USE_MOCK_ALERTS) {
    await fakeLatency();
    const alert = findAlert(id);
    requireStatus(alert, "analysis_failed");
    alert.status = "received";
    return structuredClone(alert);
  }
  await apiClient.alerts.retry(id, csrfToken);
  return getAlertDetail(id);
}

// Anula la reversión automática: el host permanece aislado hasta su liberación manual.
export async function keepAlert(id, { actionId, csrfToken } = {}) {
  if (USE_MOCK_ALERTS) {
    await fakeLatency();
    expireContainments();
    const alert = findAlert(id);
    requireStatus(alert, "contained");
    if (!alert.containment_expires_at) {
      throw new Error("La alerta ya no admite esta acción");
    }
    alert.containment_expires_at = null;
    return structuredClone(alert);
  }
  requireAction(actionId);
  await apiClient.actions.keep(actionId, csrfToken);
  return getAlertDetail(id);
}

export async function revertAlert(id, { actionId, csrfToken } = {}) {
  if (USE_MOCK_ALERTS) {
    await fakeLatency();
    expireContainments();
    const alert = findAlert(id);
    requireStatus(alert, "contained");
    alert.status = "reverted";
    alert.containment_expires_at = null;
    setMockHostStatus(alert.host_id, "normal");
    return structuredClone(alert);
  }
  requireAction(actionId);
  await apiClient.actions.release(actionId, csrfToken);
  return getAlertDetail(id);
}
