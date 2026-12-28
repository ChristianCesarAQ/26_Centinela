import { apiClient } from "../api/apiClient.js";
import { hostFromApi } from "../api/adapters.js";
import { SEGMENTS, USE_MOCK_HOSTS } from "../config/constants.js";
import { mockHosts } from "../data/mock/hosts.js";

const PAGE_SIZE = 100;
let mockState = structuredClone(mockHosts);

const fakeLatency = () => new Promise((resolve) => setTimeout(resolve, 200));

function hostFromMock(host) {
  return {
    ...host,
    protected: host.protected ?? host.whitelisted ?? false,
    activeAlerts: host.activeAlerts ?? host.active_alerts ?? 0,
    lastSeen: host.lastSeen ?? host.last_seen ?? null,
  };
}

export async function fetchAllHosts() {
  const hosts = [];
  for (let page = 1; ; page += 1) {
    const result = await apiClient.hosts.list({ page, pageSize: PAGE_SIZE });
    if (!Array.isArray(result.items) || !Number.isInteger(result.total)) {
      throw new Error("La API devolvió una respuesta de hosts inválida.");
    }
    hosts.push(...result.items.map(hostFromApi));
    if (result.items.length === 0 || hosts.length >= result.total) return hosts;
  }
}

export async function getHosts() {
  if (USE_MOCK_HOSTS) {
    await fakeLatency();
    return structuredClone(mockState).map(hostFromMock);
  }
  return fetchAllHosts();
}

async function getActiveAction(hostId) {
  const detail = await apiClient.hosts.get(hostId);
  if (!Array.isArray(detail.actions)) {
    throw new Error("La API no devolvió las acciones de contención del host.");
  }
  const action = detail.actions.find(
    (item) => Number(item.host_id) === Number(hostId) && item.status === "executed",
  );
  if (!action) throw new Error("No se encontró una acción activa para este host.");
  return action;
}

export async function keepHost(hostId, { csrfToken } = {}) {
  if (USE_MOCK_HOSTS) {
    throw new Error("Mantener la contención no está disponible en modo demo.");
  }
  const action = await getActiveAction(hostId);
  return apiClient.actions.keep(action.action_id, csrfToken);
}

export async function releaseHost(hostId, { csrfToken } = {}) {
  if (USE_MOCK_HOSTS) {
    await fakeLatency();
    mockState = mockState.map((host) =>
      String(host.id) === String(hostId)
        ? { ...host, status: "normal", segments: [SEGMENTS.corp] }
        : host,
    );
    return structuredClone(mockState.find((host) => String(host.id) === String(hostId)));
  }
  const action = await getActiveAction(hostId);
  return apiClient.actions.release(action.action_id, csrfToken);
}

export function setMockHostStatus(hostId, status) {
  mockState = mockState.map((host) =>
    String(host.id) === String(hostId)
      ? {
          ...host,
          status,
          containmentSimulated: status === "quarantined" ? true : null,
          segments: status === "quarantined" ? [SEGMENTS.quarantine] : [SEGMENTS.corp],
        }
      : host,
  );
}
