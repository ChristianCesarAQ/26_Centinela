import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, apiClient, setUnauthorizedHandler } from "../api/apiClient";
import { AuthContext } from "./authContext";

// Estados posibles de la sesión:
//   "loading"        se está comprobando con el backend
//   "authenticated"  sesión activa; user y csrfToken disponibles
//   "anonymous"      sin sesión
//   "error"          no fue posible determinarlo por un fallo de conexión
//
// El token de sesión reside en una cookie HttpOnly, inaccesible desde JavaScript. El
// token CSRF se mantiene solo en memoria para no dejarlo en un almacenamiento persistente.
const ANONYMOUS = { status: "anonymous", user: null, csrfToken: null };

export function AuthProvider({ children }) {
  const [state, setState] = useState({ ...ANONYMOUS, status: "loading" });
  const [attempt, setAttempt] = useState(0);

  // Restablece la sesión al cargar la aplicación y en cada reintento.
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

  // Un 401 en cualquier petición implica que la sesión venció o fue revocada.
  useEffect(() => {
    setUnauthorizedHandler(() => setState(ANONYMOUS));
    return () => setUnauthorizedHandler(null);
  }, []);

  // Los errores se propagan: mostrarlos corresponde a la pantalla de acceso.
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
      // La sesión local se cierra aunque el backend no responda o ya la diera por vencida.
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