"""Operaciones de persistencia sobre alertas, hosts y decisiones.

Ninguna función confirma la transacción; el llamador define qué operaciones forman
una unidad atómica.
"""

from __future__ import annotations

from datetime import datetime
from ipaddress import ip_address

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.alerts import AlertPriority, AnomalyAlert, HostKind

from .models import (
    Action,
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
    """El sensor no figura en el inventario o está inactivo."""


class UnknownAlertError(LookupError):
    """La alerta no existe."""


class InvalidAlertTransition(ValueError):
    """La transición solicitada no está permitida desde el estado actual."""


# Máquina de estados de la alerta: estado actual -> estados alcanzables. Un conjunto
# vacío identifica un estado final.
ALERT_TRANSITIONS = {
    "received": {
        "pending_approval",
        "approved",
        "rejected",
        "logged",
        "escalated",
        "analysis_failed",
    },
    "escalated": {"resolved"},
    "analysis_failed": {"received"},
    "pending_approval": {"approved", "rejected"},
    "approved": {"contained", "rejected"},
    "contained": {"reverted"},
    "rejected": set(),
    "reverted": set(),
    "logged": set(),
    "resolved": set(),
}


def upsert_host(session: Session, ip: str, seen_at) -> int:
    """Registra la actividad de una IP y devuelve su identificador.

    ``last_seen`` nunca retrocede, aunque las alertas lleguen desordenadas.
    """
    stmt = pg_insert(Host).values(ip_address=ip, first_seen=seen_at, last_seen=seen_at)
    stmt = stmt.on_conflict_do_update(
        index_elements=["ip_address"],
        set_={"last_seen": func.greatest(Host.last_seen, stmt.excluded.last_seen)},
    ).returning(Host.host_id)
    return session.execute(stmt).scalar_one()


def _touch_host(session: Session, ip: str, seen_at: datetime) -> None:
    """Registra la actividad de un host conocido.

    No da de alta la IP: el origen podría ser externo o tener la dirección falsificada.
    """
    session.execute(
        update(Host)
        .where(Host.ip_address == ip)
        .values(last_seen=func.greatest(Host.last_seen, seen_at))
    )


def recent_autonomous_decision_times(session: Session, since: datetime) -> list[datetime]:
    """Fechas de las decisiones autónomas que computan para el límite horario."""
    return list(
        session.scalars(
            select(PolicyDecision.evaluated_at).where(
                PolicyDecision.decision_type == "autonomous",
                PolicyDecision.evaluated_at >= since,
            )
        )
    )


def is_contained(session: Session, host_id: int) -> bool:
    """Indica si alguna alerta mantiene aislado al host."""
    active = session.scalar(
        select(Action.action_id)
        .join(PolicyDecision, PolicyDecision.decision_id == Action.decision_id)
        .where(PolicyDecision.target_host_id == host_id, Action.status == "executed")
        .limit(1)
    )
    return active is not None


def is_blocked(session: Session, ip: str) -> bool:
    """Indica si alguna alerta mantiene bloqueada una dirección externa."""
    active = session.scalar(
        select(Action.action_id)
        .join(PolicyDecision, PolicyDecision.decision_id == Action.decision_id)
        .join(Alert, Alert.alert_id == PolicyDecision.alert_id)
        .where(Alert.source_ip == ip, Action.action_type == "block_ip", Action.status == "executed")
        .limit(1)
    )
    return active is not None


def save_alert(
    session: Session,
    alert: AnomalyAlert,
    origin_kind: HostKind | None = None,
    priority: AlertPriority = AlertPriority.NORMAL,
) -> bool:
    """Persiste la alerta con sus métricas; devuelve False si ya estaba registrada.

    La detección de duplicados recae en las restricciones de unicidad y no en una
    consulta previa, por lo que es segura ante envíos simultáneos.
    """
    sensor_id = session.scalar(
        select(Sensor.sensor_id).where(Sensor.name == alert.sensor_id, Sensor.is_active.is_(True))
    )
    if sensor_id is None:
        raise UnknownSensorError(f"Sensor no registrado: {alert.sensor_id}")

    source_ip, target_ip = (str(ip_address(ip)) for ip in (alert.source_ip, alert.target_ip))
    # Siempre en el mismo orden, para que dos alertas cruzadas no se bloqueen entre sí.
    for ip in sorted((source_ip, target_ip)):
        if ip == target_ip:
            host_id = upsert_host(session, ip, alert.observed_at)
        else:
            _touch_host(session, ip, alert.observed_at)

    inserted = session.execute(
        pg_insert(Alert)
        .values(
            alert_id=alert.alert_id,
            sensor_id=sensor_id,
            host_id=host_id,
            source_ip=source_ip,
            observed_at=alert.observed_at,
            window_start=alert.window_start,
            window_end=alert.window_end,
            origin_kind=origin_kind,
            priority=priority,
            anomaly_score=alert.anomaly_score,
            status="received",
        )
        .on_conflict_do_nothing()  # mismo UUID, o mismo sensor, origen, destino y ventana
        .returning(Alert.alert_id)
    ).scalar_one_or_none()

    if inserted is None:
        return False

    session.add(
        AlertFeatures(
            alert_id=alert.alert_id,
            usual_max=alert.usual_max.model_dump() if alert.usual_max else None,
            **alert.features.model_dump(),
        )
    )
    session.add(
        AlertStatusHistory(
            alert_id=alert.alert_id,
            old_status=None,
            new_status="received",
            reason="Alerta recibida del sensor",
        )
    )
    session.add(
        AuditEvent(
            event_type="alert_received",
            entity_type="alert",
            entity_id=str(alert.alert_id),
        )
    )
    session.flush()
    return True


def transition_alert(
    session: Session,
    alert_id,
    new_status: str,
    reason: str | None = None,
    changed_by: int | None = None,
) -> str:
    """Cambia el estado de una alerta y añade la transición a su historial.

    Bloquea la fila para que dos procesos no apliquen transiciones incompatibles sobre
    el mismo estado de partida.
    """
    if new_status not in ALERT_TRANSITIONS:
        raise InvalidAlertTransition(f"Estado desconocido: {new_status}")

    alert = session.scalar(select(Alert).where(Alert.alert_id == alert_id).with_for_update())
    if alert is None:
        raise UnknownAlertError(f"Alerta no encontrada: {alert_id}")
    if new_status not in ALERT_TRANSITIONS[alert.status]:
        raise InvalidAlertTransition(f"No se puede pasar de {alert.status} a {new_status}")
    if changed_by is not None:
        user_exists = session.scalar(
            select(func.count()).select_from(User).where(User.user_id == changed_by)
        )
        if not user_exists:
            raise ValueError(f"Usuario no encontrado: {changed_by}")

    old_status = alert.status
    alert.status = new_status
    session.add(
        AlertStatusHistory(
            alert_id=alert_id,
            old_status=old_status,
            new_status=new_status,
            changed_by=changed_by,
            reason=reason,
        )
    )
    session.flush()
    return new_status
