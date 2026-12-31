import assert from "node:assert/strict";
import { test } from "node:test";
import { containmentNote } from "./containmentMode.js";

test("una contención activa conserva el modo con el que se ejecutó", () => {
  const contained = { status: "contained", containment_simulated: false };
  assert.equal(containmentNote(contained, true).kind, "real");
  assert.equal(containmentNote({ ...contained, containment_simulated: true }, false).kind, "simulated");
});

test("una propuesta pendiente anuncia el modo vigente", () => {
  assert.equal(containmentNote({ status: "pending_approval" }, true).kind, "simulated");
  assert.equal(containmentNote({ status: "approved" }, false).kind, "real");
});

test("un modo desconocido no se presenta como real ni como simulado", () => {
  assert.equal(containmentNote({ status: "pending_approval" }, null).kind, "unknown");
  assert.equal(containmentNote({ status: "contained", containment_simulated: null }, true), null);
});

test("un origen externo se bloquea en el firewall, no pasa a cuarentena", () => {
  const external = { status: "pending_approval", blocks_ip: true };
  assert.match(containmentNote(external, false).text, /firewall/);
  assert.match(containmentNote({ ...external, status: "contained", containment_simulated: false }, false).text, /firewall/);
  assert.doesNotMatch(containmentNote({ status: "pending_approval" }, false).text, /firewall/);
});

test("las alertas sin contención no muestran el modo", () => {
  assert.equal(containmentNote({ status: "logged" }, false), null);
});
