import assert from "node:assert/strict";
import { test } from "node:test";
import { alertDetailFromApi, alertFromApi, hostFromApi } from "./adapters.js";

const hostsById = new Map([[2, { name: "client-b", ip: "172.30.0.12" }]]);

const apiAlert = {
  alert_id: "a1b2c3d4-0000-4000-8000-000000000001",
  sensor_id: 1,
  host_id: 2,
  anomaly_score: 0.91,
  status: "contained",
  is_read: true,
  observed_at: "2026-11-14T10:00:00Z",
  received_at: "2026-11-14T10:00:01Z",
  decision: {
    decision_type: "autonomous",
    confidence: 0.95,
    ttl_min: 30,
    reason: "Puntaje alto y host no protegido",
  },
};

test("un host en cuarentena conserva los campos del inventario real", () => {
  const host = hostFromApi({
    host_id: 2,
    ip_address: "172.30.0.12",
    hostname: "client-b",
    is_protected: false,
    is_registered: true,
    status: "quarantine",
    active_alerts: 1,
    last_seen: "2026-11-14T10:00:00Z",
  });
  assert.equal(host.status, "quarantined");
  assert.equal(host.name, "client-b");
  assert.equal(host.protected, false);
  assert.equal(host.registered, true);
  assert.equal(host.activeAlerts, 1);
  assert.equal(host.lastSeen, "2026-11-14T10:00:00Z");
  assert.equal("segments" in host, false);
});

test("un host protegido sin hostname se muestra por su IP", () => {
  const host = hostFromApi({
    host_id: 9,
    ip_address: "172.30.0.99",
    hostname: null,
    is_protected: true,
    is_registered: false,
    status: "protected",
    active_alerts: 0,
    last_seen: null,
  });
  assert.equal(host.name, "172.30.0.99");
  assert.equal(host.status, "protected");
  assert.equal(host.protected, true);
  assert.equal(host.registered, false);
});

test("la alerta toma el nombre del host y la expiración de su acción", () => {
  const actionsByAlert = new Map([
    [
      apiAlert.alert_id,
      { action_id: 14, expires_at: "2026-11-14T10:30:00Z", simulated: true },
    ],
  ]);
  const alert = alertFromApi(apiAlert, { hostsById, actionsByAlert });
  assert.equal(alert.id, apiAlert.alert_id);
  assert.equal(alert.host_id, "client-b");
  assert.equal(alert.host_ref, 2);
  assert.equal(alert.score, 0.91);
  assert.equal(alert.is_read, true);
  assert.equal(alert.action_id, 14);
  assert.equal(alert.containment_expires_at, "2026-11-14T10:30:00Z");
  assert.equal(alert.containment_simulated, true);
  assert.equal(alert.features, null);
});

test("un host desconocido no rompe la alerta", () => {
  const alert = alertFromApi({ ...apiAlert, host_id: 77 });
  assert.equal(alert.host_id, "host #77");
});

test("el detalle usa el razonamiento del análisis y el contexto recuperado", () => {
  const detail = alertDetailFromApi(
    {
      ...apiAlert,
      features: { dst_ports_distinct: 1000 },
      analyses: [
        {
          rationale: "Escaneo de puertos",
          status: "completed",
          confidence: 0.9,
          context_doc_ids: ["Incidente_001"],
          errors: [],
        },
      ],
      actions: [
        { action_id: 14, status: "released", expires_at: null },
        { action_id: 15, status: "executed", expires_at: "2026-11-14T10:30:00Z" },
      ],
      history: [],
      reviews: [],
      audit_events: [],
    },
    { hostsById, contextDoc: { id: "Incidente_001", text: "INCIDENTE Incidente_001" } },
  );
  assert.equal(detail.reasoning, "Escaneo de puertos");
  assert.equal(detail.analysis_status, "completed");
  assert.equal(detail.confidence, 0.9);
  assert.equal(detail.retrieved_context.source.document_id, "Incidente_001");
  assert.equal(detail.action_id, 15);
  assert.equal(detail.features.dst_ports_distinct, 1000);
});

test("el detalle conserva los errores registrados cuando falla el análisis", () => {
  const detail = alertDetailFromApi(
    {
      ...apiAlert,
      features: {},
      analyses: [
        {
          status: "failed",
          errors: ["El modelo no respondió (APITimeoutError)"],
        },
      ],
      actions: [],
      history: [],
      reviews: [],
      audit_events: [],
    },
    { hostsById },
  );
  assert.equal(detail.analysis_status, "failed");
  assert.deepEqual(detail.analysis_errors, ["El modelo no respondió (APITimeoutError)"]);
});

test("sin documento de contexto, el detalle queda sin contexto", () => {
  const detail = alertDetailFromApi(
    {
      ...apiAlert,
      features: {},
      analyses: [],
      actions: [],
      history: [],
      reviews: [],
      audit_events: [],
    },
    { hostsById, contextDoc: null },
  );
  assert.equal(detail.retrieved_context, null);
  assert.equal(detail.reasoning, "Puntaje alto y host no protegido");
});
