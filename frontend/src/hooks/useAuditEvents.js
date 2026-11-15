import { useCallback, useEffect, useState } from "react";
import { getAuditEvents } from "../services/auditEventsService";

const PAGE_SIZE = 20;
const EMPTY_FILTERS = {
  eventType: "",
  entityType: "",
  entityId: "",
};

export function useAuditEvents() {
  const [events, setEvents] = useState([]);
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [refreshToken, setRefreshToken] = useState(0);

  useEffect(() => {
    let active = true;

    getAuditEvents({ page, pageSize: PAGE_SIZE, ...filters })
      .then((result) => {
        if (!active) return;
        setEvents(result.items);
        setTotal(result.total);
      })
      .catch((requestError) => {
        if (active) setError(requestError.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [filters, page, refreshToken]);

  const applyFilters = useCallback((nextFilters) => {
    setLoading(true);
    setError(null);
    setFilters({
      eventType: nextFilters.eventType.trim(),
      entityType: nextFilters.entityType.trim(),
      entityId: nextFilters.entityId.trim(),
    });
    setPage(1);
  }, []);

  const changePage = useCallback((nextPage) => {
    setLoading(true);
    setError(null);
    setPage(nextPage);
  }, []);

  const refresh = useCallback(() => {
    setLoading(true);
    setError(null);
    setRefreshToken((token) => token + 1);
  }, []);

  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return {
    events,
    filters,
    page,
    pageCount,
    total,
    loading,
    error,
    applyFilters,
    setPage: changePage,
    refresh,
  };
}
