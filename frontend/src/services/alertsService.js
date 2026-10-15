import { CONTAINMENT_TTL_SECONDS, USE_MOCK } from "../config/constants";
import { mockAlerts } from "../data/mock/alerts";
import { setMockHostStatus } from "./hostsService";

// [DEMO] Copia en memoria; al recargar la página vuelve al estado inicial.
let mockState = structuredClone(mockAlerts);

const fakeLatency = () => new Promise((resolve) => setTimeout(resolve, 200));

// [DEMO] Imita al backend: al vencer containment_expires_at la contención
// se revierte sola y el host vuelve a vlan-corp.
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

// Mismos errores que define el contrato: 404 (no existe) y 409 (ya no aplica).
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

export async function getAlerts() {
  if (USE_MOCK) {
    await fakeLatency();
    expireContainments();
    return structuredClone(mockState);
  }
  // TODO(backend): GET /alerts
  throw new Error("getAlerts: API real aún no implementada");
}

export async function approveAlert(id) {
  if (USE_MOCK) {
    await fakeLatency();
    expireContainments();
    const alert = findAlert(id);
    requireStatus(alert, "pending_approval");
    alert.status = "contained";
    alert.containment_expires_at = new Date(
      Date.now() + CONTAINMENT_TTL_SECONDS * 1000,
    ).toISOString();
    setMockHostStatus(alert.host_id, "quarantined");
    return structuredClone(alert);
  }
  // TODO(backend): POST /alerts/{id}/approve
  throw new Error("approveAlert: API real aún no implementada");
}

export async function rejectAlert(id) {
  if (USE_MOCK) {
    await fakeLatency();
    expireContainments();
    const alert = findAlert(id);
    requireStatus(alert, "pending_approval");
    alert.status = "rejected";
    return structuredClone(alert);
  }
  // TODO(backend): POST /alerts/{id}/reject
  throw new Error("rejectAlert: API real aún no implementada");
}

// Cancela la reversión automática: la alerta sigue "contained" pero sin fecha.
export async function keepAlert(id) {
  if (USE_MOCK) {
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
  // TODO(backend): POST /alerts/{id}/keep
  throw new Error("keepAlert: API real aún no implementada");
}

export async function revertAlert(id) {
  if (USE_MOCK) {
    await fakeLatency();
    expireContainments();
    const alert = findAlert(id);
    requireStatus(alert, "contained");
    alert.status = "reverted";
    alert.containment_expires_at = null;
    setMockHostStatus(alert.host_id, "normal");
    return structuredClone(alert);
  }
  // TODO(backend): POST /alerts/{id}/revert
  throw new Error("revertAlert: API real aún no implementada");
}
