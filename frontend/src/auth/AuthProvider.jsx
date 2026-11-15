import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, apiClient, setUnauthorizedHandler } from "../api/apiClient";
import { AuthContext } from "./authContext";

// status: "loading"       comprobando la sesión al abrir la página
//         "authenticated" hay sesión (user y csrfToken disponibles)
//         "anonymous"     sin sesión
//         "error"         no se pudo contactar con el backend
// El token de sesión vive en una cookie HttpOnly: JavaScript nunca lo ve.
// El token CSRF sí se guarda aquí, solo en memoria (no en localStorage).
const ANONYMOUS = { status: "anonymous", user: null, csrfToken: null };

export function AuthProvider({ children }) {
  const [state, setState] = useState({ ...ANONYMOUS, status: "loading" });
  const [attempt, setAttempt] = useState(0);

  // Recupera la sesión al cargar (o al pulsar "Reintentar").
  useEffect(() => {
    let cancelled = false;
    apiClient.auth
      .me()
      .then((session) => {
        if (!cancelled) {
          setState({
            status: "authenticated",
            user: session.user,
            csrfToken: session.csrf_token,
          });
        }
      })
      .catch((error) => {
        if (cancelled) return;
        const noSession = error instanceof ApiError && error.status === 401;
        setState(noSession ? ANONYMOUS : { ...ANONYMOUS, status: "error" });
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  // Si cualquier petición recibe 401 (sesión vencida o revocada), se vuelve al login.
  useEffect(() => {
    setUnauthorizedHandler(() => setState(ANONYMOUS));
    return () => setUnauthorizedHandler(null);
  }, []);

  // Los errores de login se propagan para que la pantalla muestre el mensaje.
  const login = useCallback(async (email, password) => {
    const session = await apiClient.auth.login({ email, password });
    setState({
      status: "authenticated",
      user: session.user,
      csrfToken: session.csrf_token,
    });
  }, []);

  const logout = useCallback(async () => {
    try {
      await apiClient.auth.logout(state.csrfToken);
    } catch {
      // Si la sesión ya había vencido, igual se sale de la interfaz.
    }
    setState(ANONYMOUS);
  }, [state.csrfToken]);

  const retry = useCallback(() => {
    setState({ ...ANONYMOUS, status: "loading" });
    setAttempt((value) => value + 1);
  }, []);

  const value = useMemo(
    () => ({
      status: state.status,
      user: state.user,
      csrfToken: state.csrfToken,
      isAdmin: state.user?.role === "admin",
      login,
      logout,
      retry,
    }),
    [state, login, logout, retry],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}