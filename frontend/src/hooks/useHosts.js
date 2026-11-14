import { useCallback, useEffect, useState } from "react";
import { getHosts, releaseHost } from "../services/hostsService";

// Carga los hosts y expone sus estados de carga y error.
// La interfaz solo usa este hook, no sabe si los datos son mock o reales.
export function useHosts() {
  const [hosts, setHosts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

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
  const release = useCallback(async (hostId) => {
    try {
      await releaseHost(hostId);
      setHosts(await getHosts());
    } catch (err) {
      setError(err.message);
    }
  }, []);

  return { hosts, loading, error, release };
}