import { USE_MOCK } from "../config/constants";
import { mockHosts } from "../data/mock/hosts";

// [DEMO] Copia de trabajo de los mocks. Vive en memoria: si recargas la
// página, vuelve al estado inicial. Existe para que "Liberar host" se vea
// funcionando sin backend.
let mockState = structuredClone(mockHosts);

// Simula la espera de una llamada de red
const fakeLatency = () => new Promise((resolve) => setTimeout(resolve, 200));

// Lista todos los hosts de la red.
export async function getHosts() {
  if (USE_MOCK) {
    await fakeLatency();
    return structuredClone(mockState);
  }
  // TODO(backend): GET /hosts
  throw new Error("getHosts: API real aún no implementada");
}

// Saca un host de la cuarentena y lo devuelve a vlan-corp.
export async function releaseHost(hostId) {
  if (USE_MOCK) {
    await fakeLatency();
    mockState = mockState.map((host) =>
      host.id === hostId
        ? { ...host, status: "normal", segments: ["vlan-corp"] }
        : host,
    );
    return structuredClone(mockState.find((host) => host.id === hostId));
  }
  // TODO(backend): POST /hosts/{id}/release
  throw new Error("releaseHost: API real aún no implementada");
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