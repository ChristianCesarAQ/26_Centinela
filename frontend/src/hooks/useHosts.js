import { useCallback, useEffect, useState } from "react";
import { HOSTS_POLL_INTERVAL_MS } from "../config/constants";
import { getHosts, keepHost, releaseHost } from "../services/hostsService";

export function useHosts(csrfToken) {
  const [hosts, setHosts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [busyAction, setBusyAction] = useState(null);

  const reload = useCallback(async () => {
    try {
      setHosts(await getHosts());
      setError(null);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    let requestInFlight = false;
    const load = async () => {
      if (requestInFlight) return;
      requestInFlight = true;
      try {
        const data = await getHosts();
        if (active) {
          setHosts(data);
          setError(null);
        }
      } catch (requestError) {
        if (active) setError(requestError.message);
      } finally {
        requestInFlight = false;
        if (active) setLoading(false);
      }
    };

    load();
    const interval = window.setInterval(load, HOSTS_POLL_INTERVAL_MS);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, []);

  const runAction = useCallback(async (hostId, action, handler) => {
    setBusyId(hostId);
    setBusyAction(action);
    setActionError(null);
    try {
      await handler(hostId, { csrfToken });
      await reload();
    } catch (requestError) {
      setActionError(requestError.message);
    } finally {
      setBusyId(null);
      setBusyAction(null);
    }
  }, [csrfToken, reload]);

  const release = useCallback(
    (hostId) => runAction(hostId, "release", releaseHost),
    [runAction],
  );
  const keep = useCallback(
    (hostId) => runAction(hostId, "keep", keepHost),
    [runAction],
  );

  return {
    hosts,
    loading,
    error,
    actionError,
    busyId,
    busyAction,
    release,
    keep,
    reload,
  };
}
