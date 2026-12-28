import { useEffect, useState } from "react";
import { isContainmentSimulated } from "../services/containmentService";

// Devuelve true si la contención es simulada, false si es real y null mientras no se sabe.
// Un fallo se mantiene como desconocido: el panel no debe suponer ninguno de los dos modos.
export function useContainmentMode() {
  const [simulated, setSimulated] = useState(null);

  useEffect(() => {
    let cancelled = false;
    isContainmentSimulated()
      .then((value) => {
        if (!cancelled) setSimulated(value);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  return simulated;
}
