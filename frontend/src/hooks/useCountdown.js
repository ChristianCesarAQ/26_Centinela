import { useCallback, useSyncExternalStore } from "react";

function subscribe(onTick) {
  const timer = setInterval(onTick, 1000);
  return () => clearInterval(timer);
}

// Segundos que faltan hasta `expiresAt` (fecha ISO), o null si no hay fecha.
// Se calcula contra la fecha del backend, no con un contador propio, para
// que no se desfase si la pestaña se duerme o se recarga.
export function useCountdown(expiresAt) {
  const getSnapshot = useCallback(() => {
    if (!expiresAt) return null;
    const ms = new Date(expiresAt).getTime() - Date.now();
    return Math.max(0, Math.ceil(ms / 1000));
  }, [expiresAt]);

  return useSyncExternalStore(subscribe, getSnapshot);
}
