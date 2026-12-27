import { useEffect, useState } from "react";
import { apiClient } from "../api/apiClient";

// Métodos de acceso habilitados en el servidor (GET /auth/config).
// status: "loading" | "ready" | "error"
export function useAuthConfig() {
  const [state, setState] = useState({ status: "loading", config: null });

  useEffect(() => {
    let cancelled = false;
    apiClient.auth
      .config()
      .then((config) => {
        if (!cancelled) setState({ status: "ready", config });
      })
      .catch(() => {
        if (!cancelled) setState({ status: "error", config: null });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return state;
}