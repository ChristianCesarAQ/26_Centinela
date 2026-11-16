import { useEffect, useState } from "react";
import { getAlertDetail } from "../services/alertsService";

const DETAIL_FIELDS = [
  "features",
  "retrieved_context",
  "reasoning",
  "analysis_status",
  "confidence",
  "context_doc_ids",
  "history",
  "reviews",
  "audit_events",
];

function pickDetail(detail) {
  return Object.fromEntries(
    DETAIL_FIELDS.filter((field) => field in detail).map((field) => [field, detail[field]]),
  );
}

// La lista real no trae las características, el razonamiento ni el contexto:
// se piden al seleccionar la alerta. Con los datos de ejemplo ya vienen completos.
// Solo se toman los campos del detalle; el estado y la acción siguen saliendo de la lista.
export function useAlertDetail(alert) {
  const alertId = alert?.id ?? null;
  const status = alert?.status ?? null;
  const needsDetail = alert != null && alert.features == null;
  const key = `${alertId}:${status}`;
  const [loaded, setLoaded] = useState({ key: null, extra: null, error: null });

  useEffect(() => {
    if (!needsDetail) return undefined;
    let cancelled = false;

    getAlertDetail(alertId)
      .then((detail) => {
        if (!cancelled) setLoaded({ key, extra: pickDetail(detail), error: null });
      })
      .catch((err) => {
        if (!cancelled) setLoaded({ key, extra: null, error: err.message });
      });

    return () => {
      cancelled = true;
    };
  }, [alertId, status, needsDetail, key]);

  if (!needsDetail) return { extra: null, error: null };
  const current = loaded.key === key;
  return {
    extra: current ? loaded.extra : null,
    error: current ? loaded.error : null,
  };
}