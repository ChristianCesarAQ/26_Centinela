import { useCallback, useEffect, useState } from "react";
import { ALERTS_POLL_INTERVAL_MS } from "../config/constants";
import {
  approveAlert,
  getAlerts,
  keepAlert,
  rejectAlert,
  revertAlert,
} from "../services/alertsService";

// `error` es de la carga de la lista; `actionError` es de una acción
// (por ejemplo un 409 porque la alerta ya cambió) y no oculta la lista.
export function useAlerts() {
  const [alerts, setAlerts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [busyId, setBusyId] = useState(null);

  useEffect(() => {
    let cancelled = false;

    const load = () =>
      getAlerts()
        .then((data) => {
          if (cancelled) return;
          setAlerts(data);
          setError(null);
        })
        .catch((err) => {
          if (!cancelled) setError(err.message);
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });

    load();
    const timer = setInterval(load, ALERTS_POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  // Cada endpoint devuelve la alerta completa, así que se reemplaza tal cual.
  // Si falla, se vuelve a pedir la lista para no mostrar un estado viejo.
  const run = useCallback(async (action, alertId) => {
    setBusyId(alertId);
    setActionError(null);
    try {
      const updated = await action(alertId);
      setAlerts((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
    } catch (err) {
      setActionError(err.message);
      try {
        setAlerts(await getAlerts());
      } catch {
        // el siguiente ciclo de polling lo reintenta
      }
    } finally {
      setBusyId(null);
    }
  }, []);

  const approve = useCallback((id) => run(approveAlert, id), [run]);
  const reject = useCallback((id) => run(rejectAlert, id), [run]);
  const keep = useCallback((id) => run(keepAlert, id), [run]);
  const revert = useCallback((id) => run(revertAlert, id), [run]);

  return { alerts, loading, error, actionError, busyId, approve, reject, keep, revert };
}
