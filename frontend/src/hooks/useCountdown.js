import { useCallback, useSyncExternalStore } from "react";

function subscribe(onTick) {
  const timer = setInterval(onTick, 1000);
  return () => clearInterval(timer);
}

// Segundos restantes hasta `expiresAt` (ISO 8601), o null si no hay fecha. Se recalcula a
// partir de la hora de expiración en lugar de decrementar un contador, que se retrasaría
// cuando el navegador suspende la pestaña.
export function useCountdown(expiresAt) {
  const getSnapshot = useCallback(() => {
    if (!expiresAt) return null;
    const ms = new Date(expiresAt).getTime() - Date.now();
    return Math.max(0, Math.ceil(ms / 1000));
  }, [expiresAt]);

  return useSyncExternalStore(subscribe, getSnapshot);
}
