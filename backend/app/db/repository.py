from __future__ import annotations

from datetime import datetime
from ipaddress import ip_address
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.alerts import AnomalyAlert

from .models import (
    AgentAnalysis,
    Alert,
    AlertFeatures,
    AlertStatusHistory,
    AuditEvent,
    Host,
    PolicyDecision,
    Sensor,
    User,
)


class UnknownSensorError(LookupError):
    """El sensor no está registrado (o está inactivo)."""


class UnknownAlertError(LookupError):
    """La alerta no existe."""


class InvalidAlertTransition(ValueError):
    """La alerta no puede pasar al estado solicitado."""


ALERT_TRANSITIONS = {
    "received": {"pending_approval", "approved", "rejected", "logged"},
    "pending_approval": {"approved", "rejected"},
    "approved": {"contained", "rejected"},
    "contained": {"reverted"},
    "rejected": set(),
    "reverted": set(),
    "logged": set(),
}


def upsert_host(session: Session, ip: str, seen_at) -> int:
    stmt = pg_insert(Host).values(ip_address=ip, first_seen=seen_at, last_seen=seen_at)
    stmt = stmt.on_conflict_do_update(
        index_elements=["ip_address"],
        set_={"last_seen": func.greatest(Host.last_seen, stmt.excluded.last_seen)},
    ).returning(Host.host_id)
    return session.execute(stmt).scalar_one()


def recent_autonomous_decision_times(session: Session, since: datetime) -> list[datetime]:
    return list(session.scalars(
        select(PolicyDecision.evaluated_at).where(
            PolicyDecision.decision_type == "autonomous",
            PolicyDecision.evaluated_at >= since,
        )
    ))


def find_retryable_alert_id(session: Session, alert: AnomalyAlert) -> UUID | None:
    """Alerta de la misma ventana cuyo análisis falló y sigue sin decisión."""
    failed_analysis = select(AgentAnalysis.analysis_id).where(
        AgentAnalysis.alert_id == Alert.alert_id,
        AgentAnalysis.status == "failed",
    )
    return session.scalar(
        select(Alert.alert_id)
        .join(Sensor, Alert.sensor_id == Sensor.sensor_id)
        .join(Host, Alert.host_id == Host.host_id)
        .where(
            Sensor.name == alert.sensor_id,
            Host.ip_address == str(ip_address(alert.target_ip)),
            Alert.source_ip == str(ip_address(alert.source_ip)),
            Alert.window_start == alert.window_start,
            Alert.window_end == alert.window_end,
            Alert.status == "received",
            failed_analysis.exists(),
        )
    )


def save_alert(session: Session, alert: AnomalyAlert) -> bool:
    """Guarda la alerta y sus características. Devuelve False si ya existía.

    No hace commit: úsala dentro de `with session.begin():`.
    """
    sensor_id = session.scalar(
        select(Sensor.sensor_id).where(
            Sensor.name == alert.sensor_id, Sensor.is_active.is_(True)
        )
    )
    if sensor_id is None:
        raise UnknownSensorError(f"Sensor no registrado: {alert.sensor_id}")

    host_id = upsert_host(session, str(ip_address(alert.target_ip)), alert.observed_at)

    inserted = session.execute(
        pg_insert(Alert)
        .values(
            alert_id=alert.alert_id,
            sensor_id=sensor_id,
            host_id=host_id,
            source_ip=str(ip_address(alert.source_ip)),
            observed_at=alert.observed_at,
            window_start=alert.window_start,
            window_end=alert.window_end,
            anomaly_score=alert.anomaly_score,
            status="received",
        )
        .on_conflict_do_nothing()  # mismo alert_id o misma ventana sensor+host
        .returning(Alert.alert_id)
    ).scalar_one_or_none()

    if inserted is None:
        return False

    session.add(AlertFeatures(alert_id=alert.alert_id, **alert.features.model_dump()))
    session.add(AlertStatusHistory(
        alert_id=alert.alert_id,
        old_status=None,
        new_status="received",
        reason="Alerta recibida del sensor",
    ))
    session.add(AuditEvent(
        event_type="alert_received",
        entity_type="alert",
        entity_id=str(alert.alert_id),
    ))
    session.flush()
    return True


def transition_alert(
    session: Session,
    alert_id,
    new_status: str,
    reason: str | None = None,
    changed_by: int | None = None,
) -> str:
    """Cambia el estado de una alerta y registra la transición atómicamente."""
    if new_status not in ALERT_TRANSITIONS:
        raise InvalidAlertTransition(f"Estado desconocido: {new_status}")

    alert = session.scalar(
        select(Alert).where(Alert.alert_id == alert_id).with_for_update())
    if alert is None:
        raise UnknownAlertError(f"Alerta no encontrada: {alert_id}")
    if new_status not in ALERT_TRANSITIONS[alert.status]:
        raise InvalidAlertTransition(
            f"No se puede pasar de {alert.status} a {new_status}")
    if changed_by is not None:
        user_exists = session.scalar(
            select(func.count()).select_from(User).where(User.user_id == changed_by)
        )
        if not user_exists:
            raise ValueError(f"Usuario no encontrado: {changed_by}")

    old_status = alert.status
    alert.status = new_status
    session.add(AlertStatusHistory(
        alert_id=alert_id,
        old_status=old_status,
        new_status=new_status,
        changed_by=changed_by,
        reason=reason,
    ))
    session.flush()
    return new_status