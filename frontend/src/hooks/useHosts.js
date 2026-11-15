import { useCallback, useEffect, useState } from "react";
import { useAuth } from "../auth/useAuth";
import { getHosts, releaseHost } from "../services/hostsService";

// Carga los hosts y expone sus estados de carga y error.
// `actionError` es del botón "Liberar host" y no oculta la lista.
export function useHosts() {
  const { csrfToken } = useAuth();
  const [hosts, setHosts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [actionError, setActionError] = useState(null);

  useEffect(() => {
    // "cancelled" evita actualizar el estado si el componente se desmontó
    // antes de que llegara la respuesta.
    let cancelled = false;

    getHosts()
      .then((data) => {
        if (!cancelled) setHosts(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  // Saca un host de cuarentena y vuelve a pedir la lista actualizada.
  const release = useCallback(
    async (hostId) => {
      setActionError(null);
      try {
        await releaseHost(hostId, { csrfToken });
        setHosts(await getHosts());
      } catch (err) {
        setActionError(err.message);
      }
    },
    [csrfToken],
  );

  return { hosts, loading, error, actionError, release };
}
