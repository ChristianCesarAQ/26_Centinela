import { useCallback, useEffect, useState } from "react";
import { useAuth } from "../auth/useAuth";
import { ALERTS_POLL_INTERVAL_MS } from "../config/constants";
import {
  approveAlert,
  getAlerts,
  getUnreadAlertsCount,
  keepAlert,
  markAlertRead,
  rejectAlert,
  revertAlert,
} from "../services/alertsService";

// `error` es de la carga de la lista; `actionError` es de una acción
// (por ejemplo un 409 porque la alerta ya cambió) y no oculta la lista.
export function useAlerts() {
  const { csrfToken } = useAuth();
  const [alerts, setAlerts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [unreadCount, setUnreadCount] = useState(null);
  const [unreadError, setUnreadError] = useState(null);

  useEffect(() => {
    let cancelled = false;

    const load = () => {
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
      getUnreadAlertsCount()
        .then((count) => {
          if (cancelled) return;
          setUnreadCount(count);
          setUnreadError(null);
        })
        .catch((err) => {
          if (!cancelled) setUnreadError(err.message);
        });
    };

    load();
    const timer = setInterval(load, ALERTS_POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  // Cada acción devuelve la alerta completa, así que se reemplaza tal cual.
  // Si falla, se vuelve a pedir la lista para no mostrar un estado viejo.
  const run = useCallback(
    async (action, alertId, extra = {}) => {
      setBusyId(alertId);
      setActionError(null);
      try {
        const updated = await action(alertId, { csrfToken, ...extra });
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
    },
    [csrfToken],
  );

  const approve = useCallback((id) => run(approveAlert, id), [run]);
  const reject = useCallback((id) => run(rejectAlert, id), [run]);
  const markRead = useCallback(
    async (id) => {
      if (alerts.find((alert) => alert.id === id)?.is_read) return;
      try {
        await markAlertRead(id, { csrfToken });
        setAlerts((previous) =>
          previous.map((alert) =>
            alert.id === id ? { ...alert, is_read: true } : alert,
          ),
        );
        setUnreadCount((count) => (count == null ? count : Math.max(0, count - 1)));
        setActionError(null);
      } catch (err) {
        setActionError(err.message);
      }
    },
    [alerts, csrfToken],
  );

  // Mantener y revertir actúan sobre la acción de contención, no sobre la alerta.
  const keep = useCallback(
    (id) => run(keepAlert, id, { actionId: alerts.find((a) => a.id === id)?.action_id }),
    [run, alerts],
  );
  const revert = useCallback(
    (id) => run(revertAlert, id, { actionId: alerts.find((a) => a.id === id)?.action_id }),
    [run, alerts],
  );

  return {
    alerts,
    loading,
    error,
    actionError,
    busyId,
    unreadCount,
    unreadError,
    markRead,
    approve,
    reject,
    keep,
    revert,
  };
}
