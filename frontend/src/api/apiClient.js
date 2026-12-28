const API_BASE_URL = (
  import.meta.env?.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(message, { status, detail }) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function buildUrl(path, query = {}) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null) {
      search.set(key, String(value));
    }
  }

  const queryString = search.toString();
  return `${API_BASE_URL}${path}${queryString ? `?${queryString}` : ""}`;
}

function errorMessage(payload, status) {
  const detail =
    payload && typeof payload === "object" ? payload.detail : undefined;

  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => item?.msg)
      .filter((message) => typeof message === "string");
    if (messages.length) {
      return messages.join("; ");
    }
  }
  return `La solicitud falló (HTTP ${status}).`;
}
let unauthorizedHandler = null;

// Permite que AuthProvider reaccione a una sesión vencida sin que el cliente HTTP dependa
// de React.
export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler;
}

async function request(
  path,
  { method = "GET", body, csrfToken, requireCsrf = false, query } = {},
) {
  if (requireCsrf && (typeof csrfToken !== "string" || !csrfToken.trim())) {
    throw new TypeError("Se requiere el token CSRF para esta operación.");
  }

  const headers = { Accept: "application/json" };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (csrfToken) {
    headers["X-CSRF-Token"] = csrfToken;
  }

  const response = await fetch(buildUrl(path, query), {
    method,
    credentials: "include",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  // En /auth/ un 401 es una respuesta esperada (sin sesión o credenciales incorrectas) y
  // no significa que una sesión haya vencido.
  if (response.status === 401 && !path.startsWith("/auth/")) {
    unauthorizedHandler?.();
  }

  if (response.status === 204) {
    if (!response.ok) {
      throw new ApiError(`La solicitud falló (HTTP ${response.status}).`, {
        status: response.status,
        detail: undefined,
      });
    }
    return undefined;
  }

  const responseText = await response.text();
  let payload;
  if (responseText) {
    try {
      payload = JSON.parse(responseText);
    } catch {
      if (response.ok) {
        throw new ApiError("La API devolvió una respuesta JSON inválida.", {
          status: response.status,
          detail: responseText,
        });
      }
      payload = responseText;
    }
  }

  if (!response.ok) {
    throw new ApiError(errorMessage(payload, response.status), {
      status: response.status,
      detail:
        payload && typeof payload === "object" && "detail" in payload
          ? payload.detail
          : payload,
    });
  }

  if (payload === undefined) {
    throw new ApiError("La API devolvió una respuesta vacía inesperada.", {
      status: response.status,
      detail: undefined,
    });
  }
  return payload;
}

function paginationQuery({ page, pageSize, ...filters } = {}) {
  const query = { page, page_size: pageSize };
  for (const [key, value] of Object.entries(filters)) {
    const queryKeys = {
      hostId: "host_id",
      sensorId: "sensor_id",
      eventType: "event_type",
      entityType: "entity_type",
      entityId: "entity_id",
    };
    const queryKey = queryKeys[key] ?? key;
    query[queryKey] = value;
  }
  return query;
}

export const apiClient = {
  auth: {
    config: () => request("/auth/config"),
    login: (credentials) =>
      request("/auth/login", { method: "POST", body: credentials }),
    me: () => request("/auth/me"),
    logout: (csrfToken) =>
      request("/auth/logout", {
        method: "POST",
        csrfToken,
        requireCsrf: true,
      }),
    register: (registration) =>
      request("/auth/register", { method: "POST", body: registration }),
  },
  hosts: {
    list: (options) =>
      request("/hosts", { query: paginationQuery(options) }),
    get: (hostId) => request(`/hosts/${encodeURIComponent(hostId)}`),
  },
  alerts: {
    list: (options) =>
      request("/alerts", { query: paginationQuery(options) }),
    unreadCount: () => request("/alerts/unread-count"),
    get: (alertId) => request(`/alerts/${encodeURIComponent(alertId)}`),
    markRead: (alertId, csrfToken) =>
      request(`/alerts/${encodeURIComponent(alertId)}/read`, {
        method: "POST",
        csrfToken,
        requireCsrf: true,
      }),
    contain: (alertId, csrfToken) =>
      request(`/alerts/${encodeURIComponent(alertId)}/contain`, {
        method: "POST",
        csrfToken,
        requireCsrf: true,
      }),
    resolve: (alertId, csrfToken) =>
      request(`/alerts/${encodeURIComponent(alertId)}/resolve`, {
        method: "POST",
        body: {},
        csrfToken,
        requireCsrf: true,
      }),
    retry: (alertId, csrfToken) =>
      request(`/alerts/${encodeURIComponent(alertId)}/retry`, {
        method: "POST",
        csrfToken,
        requireCsrf: true,
      }),
    approve: (alertId, comment, csrfToken) =>
      request(`/alerts/${encodeURIComponent(alertId)}/approve`, {
        method: "POST",
        body: { comment: comment ?? null },
        csrfToken,
        requireCsrf: true,
      }),
    reject: (alertId, comment, csrfToken) =>
      request(`/alerts/${encodeURIComponent(alertId)}/reject`, {
        method: "POST",
        body: { comment: comment ?? null },
        csrfToken,
        requireCsrf: true,
      }),
  },
  actions: {
    list: (options) =>
      request("/actions", { query: paginationQuery(options) }),
    get: (actionId) => request(`/actions/${encodeURIComponent(actionId)}`),
    keep: (actionId, csrfToken) =>
      request(`/actions/${encodeURIComponent(actionId)}/keep`, {
        method: "POST",
        csrfToken,
        requireCsrf: true,
      }),
    release: (actionId, csrfToken) =>
      request(`/actions/${encodeURIComponent(actionId)}/release`, {
        method: "POST",
        csrfToken,
        requireCsrf: true,
      }),
  },
  containment: {
    mode: () => request("/containment"),
  },
  auditEvents: {
    list: (options) =>
      request("/audit-events", { query: paginationQuery(options) }),
  },
  knowledge: {
    status: () => request("/rag/status"),
    query: (text, topK) =>
      request("/rag/query", {
        method: "POST",
        body: { text, top_k: topK },
      }),
    reindex: (csrfToken) =>
      request("/knowledge/reindex", {
        method: "POST",
        csrfToken,
        requireCsrf: true,
      }),
    documents: {
      list: () => request("/knowledge/documents"),
      get: (docId) =>
        request(`/knowledge/documents/${encodeURIComponent(docId)}`),
      create: (document, csrfToken) =>
        request("/knowledge/documents", {
          method: "POST",
          body: document,
          csrfToken,
          requireCsrf: true,
        }),
      update: (docId, text, csrfToken) =>
        request(`/knowledge/documents/${encodeURIComponent(docId)}`, {
          method: "PUT",
          body: { text },
          csrfToken,
          requireCsrf: true,
        }),
      delete: (docId, csrfToken) =>
        request(`/knowledge/documents/${encodeURIComponent(docId)}`, {
          method: "DELETE",
          csrfToken,
          requireCsrf: true,
        }),
    },
  },

};

export default apiClient;
