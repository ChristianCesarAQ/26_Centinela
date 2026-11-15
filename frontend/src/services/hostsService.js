import { apiClient } from "../api/apiClient";
import { hostFromApi } from "../api/adapters";
import { USE_MOCK_HOSTS } from "../config/constants";
import { mockHosts } from "../data/mock/hosts";

// [DEMO] Copia de trabajo de los mocks. Vive en memoria: si recargas la
// página, vuelve al estado inicial.
let mockState = structuredClone(mockHosts);

const fakeLatency = () => new Promise((resolve) => setTimeout(resolve, 200));

const PAGE_SIZE = 100;

export async function fetchAllHosts() {
  const hosts = [];
  for (let page = 1; ; page += 1) {
    const result = await apiClient.hosts.list({ page, pageSize: PAGE_SIZE });
    hosts.push(...result.items.map(hostFromApi));
    if (result.items.length === 0 || hosts.length >= result.total) return hosts;
  }
}

export async function getHosts() {
  if (USE_MOCK_HOSTS) {
    await fakeLatency();
    return structuredClone(mockState);
  }
  return fetchAllHosts();
}

// En la API se libera la acción de contención, no el host.
export async function releaseHost(hostId, { csrfToken } = {}) {
  if (USE_MOCK_HOSTS) {
    await fakeLatency();
    mockState = mockState.map((host) =>
      host.id === hostId
        ? { ...host, status: "normal", segments: ["vlan-corp"] }
        : host,
    );
    return structuredClone(mockState.find((host) => host.id === hostId));
  }
  const detail = await apiClient.hosts.get(hostId);
  const active = detail.actions.find((action) => action.status === "executed");
  if (!active) throw new Error("El host no tiene una contención activa");
  await apiClient.actions.release(active.action_id, csrfToken);
}

// [DEMO] Solo para el mock: alertsService lo usa para que aprobar o revertir
// una alerta mueva al host de segmento, como haría el backend real.
export function setMockHostStatus(hostId, status) {
  mockState = mockState.map((host) =>
    host.id === hostId
      ? {
          ...host,
          status,
          segments: status === "quarantined" ? ["vlan-quarantine"] : ["vlan-corp"],
        }
      : host,
  );
}
