import assert from "node:assert/strict";
import { test } from "node:test";
import { filterAlerts } from "./alertFilters.js";

const alerts = [
  {
    id: "alert-001",
    host_id: "client-b",
    host_ref: 2,
    status: "pending_approval",
    reasoning: "Patrón de tráfico anómalo",
    features: { dst_ports_distinct: 12 },
  },
  {
    id: "alert-002",
    host_id: "server-a",
    host_ref: 8,
    source_host: "attacker",
    priority: "critical",
    status: "contained",
  },
];

test("alert search matches host names, ids and visible status labels", () => {
  assert.deepEqual(filterAlerts(alerts, "CLIENT-B"), [alerts[0]]);
  assert.deepEqual(filterAlerts(alerts, "alert-002"), [alerts[1]]);
  assert.deepEqual(filterAlerts(alerts, "Requiere aprobación"), [alerts[0]]);
  assert.deepEqual(filterAlerts(alerts, "attacker"), [alerts[1]]);
  assert.deepEqual(filterAlerts(alerts, "critica"), [alerts[1]]);
  assert.deepEqual(filterAlerts(alerts, "trafico anomal"), [alerts[0]]);
  assert.deepEqual(filterAlerts(alerts, "dst_ports_distinct"), [alerts[0]]);
});

test("alert status filter combines with the search query", () => {
  assert.deepEqual(filterAlerts(alerts, "", "contained"), [alerts[1]]);
  assert.deepEqual(filterAlerts(alerts, "server", "pending_approval"), []);
});
