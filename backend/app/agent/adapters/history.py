"""Alertas recientes de un origen, consultadas en PostgreSQL."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.alerts import AnomalyAlert
from app.db.models import Alert, AlertFeatures

from ..models import PreviousAlert

HISTORY_WINDOW = timedelta(hours=1)
MAX_PREVIOUS_ALERTS = 5


class PerCallAlertHistory:
    """Abre una sesión por consulta y la cierra antes de invocar al modelo."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def previous(self, alert: AnomalyAlert) -> tuple[PreviousAlert, ...]:
        query = (
            select(Alert, AlertFeatures)
            .join(AlertFeatures, AlertFeatures.alert_id == Alert.alert_id)
            .where(
                Alert.source_ip == str(alert.source_ip),
                Alert.observed_at < alert.observed_at,
                Alert.observed_at >= alert.observed_at - HISTORY_WINDOW,
            )
            .order_by(desc(Alert.observed_at))
            .limit(MAX_PREVIOUS_ALERTS)
        )
        with self._session_factory() as session:
            return tuple(
                PreviousAlert(
                    observed_at=previous.observed_at,
                    anomaly_score=previous.anomaly_score,
                    dst_ports_distinct=features.dst_ports_distinct,
                    dst_ips_distinct=features.dst_ips_distinct,
                    failed_connections=features.failed_connections,
                )
                for previous, features in session.execute(query)
            )
