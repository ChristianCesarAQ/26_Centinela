import assert from "node:assert/strict";
import test from "node:test";
import { unusualValues } from "./alertExplanation.js";

const usual = { dst_ports_distinct: 4, dst_ips_distinct: 14, failed_connections: 0 };

test("solo destaca los valores que superan lo habitual", () => {
  const features = { dst_ports_distinct: 300, dst_ips_distinct: 1, failed_connections: 1 };
  assert.deepEqual(unusualValues(features, usual), [
    { key: "dst_ports_distinct", observed: 300, label: "puertos distintos", usual: 4 },
    { key: "failed_connections", observed: 1, label: "conexión fallida", usual: 0 },
  ]);
});

test("una combinación inusual no señala ningún valor", () => {
  const features = { dst_ports_distinct: 4, dst_ips_distinct: 14, failed_connections: 0 };
  assert.deepEqual(unusualValues(features, usual), []);
});

test("sin valores habituales no hay explicación", () => {
  assert.equal(unusualValues({ dst_ports_distinct: 300 }, null), null);
  assert.equal(unusualValues(null, usual), null);
});
