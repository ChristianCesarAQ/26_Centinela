import { useEffect, useState } from "react";
import { getAlertDetail } from "../services/alertsService";

const DETAIL_FIELDS = [
  "features",
  "usual_max",
  "retrieved_context",
  "reasoning",
  "analysis_status",
  "analysis_errors",
  "failure_reason",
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

// Completa la alerta seleccionada con los campos que el listado omite para ser ligero. El
// estado y la contención se siguen leyendo del listado, que se actualiza periódicamente;
// tomarlos del detalle podría mostrar un estado anterior.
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