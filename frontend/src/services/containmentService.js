import { apiClient } from "../api/apiClient.js";
import { USE_MOCK_ALERTS } from "../config/constants.js";

// Indica si las próximas contenciones se simularán o cambiarán la red.
export async function isContainmentSimulated() {
  if (USE_MOCK_ALERTS) return true;
  return (await apiClient.containment.mode()).simulated;
}
