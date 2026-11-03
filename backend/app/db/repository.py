from __future__ import annotations

from ipaddress import ip_address

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.alerts import AnomalyAlert

from .models import Alert, AlertFeatures, AuditEvent, Host, Sensor


class UnknownSensorError(LookupError):
    """El sensor no está registrado (o está inactivo)."""


def upsert_host(session: Session, ip: str, seen_at) -> int:
    stmt = pg_insert(Host).values(ip_address=ip, first_seen=seen_at, last_seen=seen_at)
    stmt = stmt.on_conflict_do_update(
        index_elements=["ip_address"],
        set_={"last_seen": func.greatest(Host.last_seen, stmt.excluded.last_seen)},
    ).returning(Host.host_id)
    return session.execute(stmt).scalar_one()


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

    host_id = upsert_host(session, str(ip_address(alert.host_id)), alert.observed_at)

    inserted = session.execute(
        pg_insert(Alert)
        .values(
            alert_id=alert.alert_id,
            sensor_id=sensor_id,
            host_id=host_id,
            observed_at=alert.observed_at,
            window_start=alert.window_start,
            window_end=alert.window_end,
            anomaly_score=alert.anomaly_score,
        )
        .on_conflict_do_nothing()  # mismo alert_id o misma ventana sensor+host
        .returning(Alert.alert_id)
    ).scalar_one_or_none()

    if inserted is None:
        return False

    session.add(AlertFeatures(alert_id=alert.alert_id, **alert.features.model_dump()))
    session.add(AuditEvent(
        event_type="alert_received",
        entity_type="alert",
        entity_id=str(alert.alert_id),
    ))
    session.flush()
    return True