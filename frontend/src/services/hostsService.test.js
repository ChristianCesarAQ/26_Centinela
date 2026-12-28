import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { getHosts, keepHost, releaseHost } from "./hostsService.js";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
});

test("getHosts maps backend fields and follows pagination", async () => {
  const requestedUrls = [];
  const makeHost = (hostId) => ({
    host_id: hostId,
    hostname: hostId === 15 ? null : `workstation-${hostId}`,
    ip_address: `10.0.0.${hostId}`,
    status: hostId === 14 ? "quarantine" : hostId === 15 ? "protected" : "normal",
    is_protected: hostId === 15,
    is_registered: hostId !== 15,
    active_alerts: hostId === 14 ? 2 : 0,
    containment_simulated: hostId === 14 ? false : null,
    last_seen: "2026-11-14T20:00:00Z",
  });
  globalThis.fetch = async (url) => {
    requestedUrls.push(url);
    const page = new URL(url).searchParams.get("page");
    const body =
      page === "1"
        ? {
            items: Array.from({ length: 100 }, (_, index) => makeHost(index + 1)),
            page: 1,
            page_size: 100,
            total: 101,
          }
        : {
            items: [makeHost(101)],
            page: 2,
            page_size: 100,
            total: 101,
          };
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  const hosts = await getHosts();

  assert.equal(requestedUrls.length, 2);
  assert.match(requestedUrls[0], /page=1&page_size=100/);
  assert.match(requestedUrls[1], /page=2&page_size=100/);
  assert.equal(hosts.length, 101);
  assert.deepEqual(hosts[13], {
    id: 14,
    name: "workstation-14",
    ip: "10.0.0.14",
    status: "quarantined",
    containmentSimulated: false,
    protected: false,
    registered: true,
    activeAlerts: 2,
    lastSeen: "2026-11-14T20:00:00Z",
  });
  assert.equal(hosts[14].name, "10.0.0.15");
  assert.equal(hosts[14].status, "protected");
  assert.equal(hosts[14].protected, true);
  assert.equal(hosts[14].registered, false);
  assert.equal(hosts.at(-1).id, 101);
});

test("releaseHost finds the active action and sends CSRF", async () => {
  const requests = [];
  globalThis.fetch = async (url, options) => {
    requests.push({ url, options });
    const body = url.endsWith("/hosts/14")
      ? {
          host_id: 14,
          actions: [
            { action_id: 81, host_id: 14, status: "released" },
            { action_id: 82, host_id: 14, status: "executed" },
          ],
        }
      : { action_id: 82, status: "released" };
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  const result = await releaseHost(14, { csrfToken: "csrf-token" });

  assert.equal(result.status, "released");
  assert.equal(requests[0].url, "http://localhost:8000/hosts/14");
  assert.equal(requests[1].url, "http://localhost:8000/actions/82/release");
  assert.equal(requests[1].options.headers["X-CSRF-Token"], "csrf-token");
});

test("keepHost disables expiration of the active action", async () => {
  const requests = [];
  globalThis.fetch = async (url, options) => {
    requests.push({ url, options });
    const body = url.endsWith("/hosts/14")
      ? {
          host_id: 14,
          actions: [{ action_id: 82, host_id: 14, status: "executed" }],
        }
      : { action_id: 82, expires_at: null };
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  const result = await keepHost(14, { csrfToken: "csrf-token" });

  assert.equal(result.expires_at, null);
  assert.equal(requests[1].url, "http://localhost:8000/actions/82/keep");
  assert.equal(requests[1].options.headers["X-CSRF-Token"], "csrf-token");
});

test("releaseHost rejects a host without an executed action", async () => {
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ host_id: 14, actions: [] }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });

  await assert.rejects(
    releaseHost(14, { csrfToken: "csrf-token" }),
    /No se encontró una acción activa/,
  );
});
