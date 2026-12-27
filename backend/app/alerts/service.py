"""Recepción de alertas: clasificación, registro y envío a la cola de análisis."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.adapters import PostgreSQLAnalysisRecorder
from app.agent.models import AnalysisRecord, AnalysisStatus
from app.db.models import Alert, AlertFeatures, AuditEvent, Host, Sensor
from app.db.repository import UnknownSensorError, save_alert, transition_alert
from app.policy import DecisionType, PolicyConfig

from . import queue
from .models import AnomalyAlert, FlowFeatures
from .triage import AlertDisposition, classify_alert

log = logging.getLogger(__name__)


class DuplicateAlertError(ValueError):
    """La alerta, o la ventana que describe, ya estaba registrada."""


@dataclass(frozen=True)
class Reception:
    alert_id: UUID
    status: str


def receive_alert(
    session: Session, alert: AnomalyAlert, policy: PolicyConfig | None = None
) -> Reception | None:
    """Registra la alerta y, si procede, la deja en cola; devuelve None si se descarta.

    Todas las escrituras pertenecen a la transacción del llamador: una alerta que requiere
    análisis nunca queda registrada fuera de la cola.
    """
    policy = policy or PolicyConfig()
    _require_active_sensor(session, alert.sensor_id)
    target = _registered_host(session, alert.target_ip)
    source = _registered_host(session, alert.source_ip)
    if target is None or target.is_protected:
        log.info("Alerta descartada: %s no es un host registrado aislable", alert.target_ip)
        return None
    disposition = classify_alert(
        alert.anomaly_score,
        is_protected=source is not None and source.is_protected,
        minimum_analysis_score=policy.medium_score_min,
    )
    if disposition is AlertDisposition.SUPPRESS:
        log.info("Alerta descartada: el origen %s está protegido", alert.source_ip)
        return None

    if not save_alert(session, alert):
        raise DuplicateAlertError("La alerta ya existe o duplica una ventana registrada")
    if disposition is AlertDisposition.LOG_ONLY:
        _record_low_score(session, alert, target, policy)
        return Reception(alert.alert_id, "logged")
    queue.enqueue(session, alert.alert_id, datetime.now(UTC))
    return Reception(alert.alert_id, "received")


def retry_analysis(session: Session, alert_id: UUID, user_id: int) -> Reception:
    """Devuelve a la cola una alerta cuyo análisis agotó los intentos."""
    transition_alert(
        session, alert_id, "received", "Análisis reintentado por un administrador", user_id
    )
    queue.enqueue(session, alert_id, datetime.now(UTC))
    session.add(
        AuditEvent(
            user_id=user_id,
            event_type="analysis_retried",
            entity_type="alert",
            entity_id=str(alert_id),
        )
    )
    return Reception(alert_id, "received")


def load_alert(session: Session, alert_id: UUID) -> AnomalyAlert:
    """Reconstruye la alerta original, con la misma validación que en su recepción."""
    alert, features, sensor_name, target_ip = session.execute(
        select(Alert, AlertFeatures, Sensor.name, Host.ip_address)
        .join(AlertFeatures, AlertFeatures.alert_id == Alert.alert_id)
        .join(Sensor, Sensor.sensor_id == Alert.sensor_id)
        .join(Host, Host.host_id == Alert.host_id)
        .where(Alert.alert_id == alert_id)
    ).one()
    return AnomalyAlert(
        alert_id=alert.alert_id,
        sensor_id=sensor_name,
        source_ip=str(alert.source_ip),
        target_ip=str(target_ip),
        observed_at=alert.observed_at,
        window_start=alert.window_start,
        window_end=alert.window_end,
        features={name: getattr(features, name) for name in FlowFeatures.model_fields},
        anomaly_score=alert.anomaly_score,
    )


def _require_active_sensor(session: Session, name: str) -> None:
    known = session.scalar(
        select(Sensor.sensor_id).where(Sensor.name == name, Sensor.is_active.is_(True))
    )
    if known is None:
        raise UnknownSensorError(f"Sensor no registrado o inactivo: {name}")


def _registered_host(session: Session, ip: str) -> Host | None:
    return session.scalar(select(Host).where(Host.ip_address == ip, Host.is_registered.is_(True)))


def _record_low_score(
    session: Session, alert: AnomalyAlert, target: Host, policy: PolicyConfig
) -> None:
    now = datetime.now(UTC)
    reason = (
        f"Score de anomalía {alert.anomaly_score:.2f} inferior al umbral "
        f"{policy.medium_score_min:.2f}; se registra sin invocar el LLM."
    )
    PostgreSQLAnalysisRecorder(session).record(
        AnalysisRecord(
            analysis_id=uuid4(),
            alert_id=alert.alert_id,
            status=AnalysisStatus.COMPLETED,
            started_at=now,
            finished_at=now,
            host_ip=alert.target_ip,
            host_name=target.hostname,
            anomaly_score=alert.anomaly_score,
            action="quarantine_host",
            confidence=0.0,
            rationale=reason,
            decision_type=DecisionType.LOG_ONLY,
            decision_reason=reason,
            target_host_id=None,
            evaluated_at=now,
            autonomous_actions_in_window=0,
        )
    )
