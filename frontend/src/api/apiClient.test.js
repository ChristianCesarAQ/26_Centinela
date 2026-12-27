import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { ApiError, apiClient, setUnauthorizedHandler } from "./apiClient.js";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
});

test("login sends JSON credentials and includes the session cookie", async () => {
  let requestUrl;
  let requestOptions;
  globalThis.fetch = async (url, options) => {
    requestUrl = url;
    requestOptions = options;
    return new Response(
      JSON.stringify({
        user: { user_id: 7, email: "analyst@example.test", role: "analyst" },
        csrf_token: "csrf-value",
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  };

  const result = await apiClient.auth.login({
    email: "analyst@example.test",
    password: "example-password",
  });

  assert.equal(requestUrl, "http://localhost:8000/auth/login");
  assert.equal(requestOptions.method, "POST");
  assert.equal(requestOptions.credentials, "include");
  assert.equal(requestOptions.headers["X-CSRF-Token"], undefined);
  assert.deepEqual(JSON.parse(requestOptions.body), {
    email: "analyst@example.test",
    password: "example-password",
  });
  assert.equal(result.csrf_token, "csrf-value");
});

test("logout requires and sends the CSRF token", async () => {
  let requestOptions;
  globalThis.fetch = async (_url, options) => {
    requestOptions = options;
    return new Response(null, { status: 204 });
  };

  await assert.rejects(apiClient.auth.logout(), TypeError);
  assert.equal(requestOptions, undefined);

  const result = await apiClient.auth.logout("csrf-value");
  assert.equal(result, undefined);
  assert.equal(requestOptions.headers["X-CSRF-Token"], "csrf-value");
  assert.equal(requestOptions.credentials, "include");
});

test("alert reviews require CSRF and use the backend query contract", async () => {
  let requestUrl;
  let requestOptions;
  globalThis.fetch = async (url, options) => {
    requestUrl = url;
    requestOptions = options;
    return new Response(JSON.stringify({ alert_status: "approved" }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  await assert.rejects(
    apiClient.alerts.approve("alert-id", "Reviewed", undefined),
    TypeError,
  );
  const result = await apiClient.alerts.approve(
    "alert-id",
    "Reviewed",
    "csrf-value",
  );

  assert.equal(
    requestUrl,
    "http://localhost:8000/alerts/alert-id/approve",
  );
  assert.equal(requestOptions.headers["X-CSRF-Token"], "csrf-value");
  assert.deepEqual(JSON.parse(requestOptions.body), { comment: "Reviewed" });
  assert.equal(result.alert_status, "approved");
});

test("alert operations require CSRF and target the alert", async () => {
  let requestUrl;
  let requestOptions;
  globalThis.fetch = async (url, options) => {
    requestUrl = url;
    requestOptions = options;
    return new Response(JSON.stringify({ alert_id: "alert-1", alert_status: "received" }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  for (const operation of ["retry", "contain", "resolve"]) {
    await assert.rejects(apiClient.alerts[operation]("alert-1"), TypeError);
    await apiClient.alerts[operation]("alert-1", "csrf-value");
    assert.equal(requestUrl, `http://localhost:8000/alerts/alert-1/${operation}`);
    assert.equal(requestOptions.method, "POST");
    assert.equal(requestOptions.headers["X-CSRF-Token"], "csrf-value");
  }
});

test("alert filters are serialized using backend parameter names", async () => {
  let requestUrl;
  globalThis.fetch = async (url) => {
    requestUrl = url;
    return new Response(
      JSON.stringify({ items: [], page: 2, page_size: 10, total: 0 }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  };

  await apiClient.alerts.list({
    page: 2,
    pageSize: 10,
    hostId: 12,
    sensorId: 3,
    status: "pending_approval",
  });

  assert.equal(
    requestUrl,
    "http://localhost:8000/alerts?page=2&page_size=10&host_id=12&sensor_id=3&status=pending_approval",
  );
});

test("audit event filters use the backend query parameter names", async () => {
  let requestUrl;
  globalThis.fetch = async (url) => {
    requestUrl = url;
    return new Response(
      JSON.stringify({ items: [], page: 2, page_size: 10, total: 0 }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  };

  await apiClient.auditEvents.list({
    page: 2,
    pageSize: 10,
    eventType: "alert_received",
    entityType: "alert",
    entityId: "alert-123",
  });

  assert.equal(
    requestUrl,
    "http://localhost:8000/audit-events?page=2&page_size=10&event_type=alert_received&entity_type=alert&entity_id=alert-123",
  );
});

test("unread alerts use the per-user routes and mark-read requires CSRF", async () => {
  const requests = [];
  globalThis.fetch = async (url, options) => {
    requests.push({ url, options });
    return options.method === "POST"
      ? new Response(null, { status: 204 })
      : new Response(JSON.stringify({ count: 3 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
  };

  assert.deepEqual(await apiClient.alerts.unreadCount(), { count: 3 });
  await assert.rejects(apiClient.alerts.markRead("alert-id"), TypeError);
  await apiClient.alerts.markRead("alert-id", "csrf-value");

  assert.deepEqual(
    requests.map(({ url, options }) => [
      url,
      options.method,
      options.headers["X-CSRF-Token"],
    ]),
    [
      ["http://localhost:8000/alerts/unread-count", "GET", undefined],
      ["http://localhost:8000/alerts/alert-id/read", "POST", "csrf-value"],
    ],
  );
});

test("manual action controls require CSRF and call their action endpoints", async () => {
  const requests = [];
  globalThis.fetch = async (url, options) => {
    requests.push({ url, options });
    return new Response(JSON.stringify({ action_id: 14, status: "released" }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  await assert.rejects(apiClient.actions.keep(14), TypeError);
  await assert.rejects(apiClient.actions.release(14), TypeError);
  assert.equal(requests.length, 0);

  await apiClient.actions.keep(14, "csrf-value");
  await apiClient.actions.release(14, "csrf-value");
  assert.deepEqual(
    requests.map(({ url, options }) => [
      url,
      options.method,
      options.headers["X-CSRF-Token"],
    ]),
    [
      ["http://localhost:8000/actions/14/keep", "POST", "csrf-value"],
      ["http://localhost:8000/actions/14/release", "POST", "csrf-value"],
    ],
  );
});

test("API failures preserve HTTP status and backend detail", async () => {
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ detail: "No autorizado" }), {
      status: 403,
      headers: { "Content-Type": "application/json" },
    });

  await assert.rejects(apiClient.auth.me(), (error) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 403);
    assert.equal(error.message, "No autorizado");
    assert.equal(error.detail, "No autorizado");
    return true;
  });
});
test("un 401 fuera de /auth avisa al manejador de sesión", async () => {
  let calls = 0;
  setUnauthorizedHandler(() => {
    calls += 1;
  });
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ detail: "No autenticado" }), {
      status: 401,
      headers: { "Content-Type": "application/json" },
    });

  await assert.rejects(apiClient.hosts.list());
  assert.equal(calls, 1);
  await assert.rejects(apiClient.auth.me());
  assert.equal(calls, 1); // /auth/ no dispara el manejador
  setUnauthorizedHandler(null);
});