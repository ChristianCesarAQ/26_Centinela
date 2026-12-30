"""Ciclo de vida de las acciones de contención en la base de datos.

El servicio de contención es quien actúa sobre la red y quien conoce su estado real; aquí se
autoriza cada acción, se ordena y se refleja el resultado. Ninguna llamada al servicio ocurre
con una transacción abierta, y la acción se confirma antes de enviar su orden: si el backend se
interrumpe, ``ContainmentMonitor`` la encuentra pendiente y la resuelve.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from secrets import token_urlsafe
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.alerts import HostKind
from app.db.models import (
    Action,
    Alert,
    AuditEvent,
    DecisionReview,
    Host,
    PolicyDecision,
)
from app.db.repository import is_blocked, is_contained, transition_alert
from app.policy import ContainmentAction

from .client import (
    ContainmentError,
    ContainmentGateway,
    ContainmentStatus,
    OutcomeUnknown,
    ServiceUnavailable,
)

log = logging.getLogger("app.containment.actions")

DEFAULT_TTL_MIN = 30

# Evento y motivo que corresponden a cada forma de terminar una contención.
_CLOSED = {
    "released": (
        "action_manually_released",
        "Contención liberada manualmente por un administrador",
    ),
    "expired": ("action_released", "TTL de contención expirado; origen liberado"),
    "lost": ("containment_lost", "La contención ya no estaba activa en la red; se cierra"),
}


class ActionAuthorizationError(ValueError):
    """El estado de la decisión, la alerta o la acción no permite la operación."""


class Delivery(NamedTuple):
    action_id: int
    status: str


def contain(
    session: Session,
    decision_id: int,
    gateway: ContainmentGateway,
    *,
    allow_reviewed: bool = False,
) -> Delivery:
    """Autoriza la acción, envía su orden y registra el resultado.

    Si no se conoce el resultado, la acción queda ``pending`` y la resuelve el monitor.
    """
    with session.begin():
        action = create_action(session, decision_id, gateway, allow_reviewed=allow_reviewed)
        action_id, order = action.action_id, action.signature.decode("ascii")
    try:
        return Delivery(action_id, deliver(session, action_id, order, gateway))
    except (ServiceUnavailable, OutcomeUnknown) as error:
        log.warning("Acción %s sin confirmar: %s", action_id, error)
        return Delivery(action_id, "pending")


def deliver(session: Session, action_id: int, order: str, gateway: ContainmentGateway) -> str:
    """Envía una orden de contención y devuelve el estado en que queda la acción.

    Puede repetirse: el servicio no ejecuta dos veces la misma orden. Propaga los fallos que
    no permiten saber si se ejecutó.
    """
    try:
        status = gateway.client.send(order)
    except (ServiceUnavailable, OutcomeUnknown):
        raise
    except ContainmentError as error:
        with session.begin():
            fail_action(session, action_id, str(error))
        return "failed"
    with session.begin():
        return apply_status(session, action_id, status).status


def create_action(
    session: Session,
    decision_id: int,
    gateway: ContainmentGateway,
    *,
    allow_reviewed: bool = False,
) -> Action:
    """Registra una acción pendiente con la orden firmada que la autoriza.

    Vuelve a comprobar la autorización contra PostgreSQL en lugar de confiar en el
    llamador: la decisión debe ser autónoma o, con ``allow_reviewed``, contar con una
    revisión humana aprobada. Una decisión solo admite otra acción si la anterior falló.
    Nunca se aísla un host protegido o ajeno al inventario, ni se bloquea una dirección que
    no sea externa.
    """
    decision = session.scalar(
        select(PolicyDecision)
        .join(Alert, Alert.alert_id == PolicyDecision.alert_id)
        .where(PolicyDecision.decision_id == decision_id)
        .with_for_update()
    )
    if decision is None:
        raise ActionAuthorizationError("Decisión inexistente")
    approved_review = session.scalar(
        select(DecisionReview.review_id).where(
            DecisionReview.decision_id == decision_id,
            DecisionReview.outcome == "approved",
        )
    )
    if decision.decision_type != "autonomous" and not (
        allow_reviewed
        and decision.decision_type == "approval_required"
        and approved_review is not None
    ):
        raise ActionAuthorizationError("La decisión no autoriza ejecución autónoma")
    alert = session.get(Alert, decision.alert_id)
    if alert is None or alert.status != "approved":
        raise ActionAuthorizationError("La alerta no está aprobada para ejecución")
    existing = session.scalar(
        select(Action)
        .where(Action.decision_id == decision_id, Action.status != "failed")
        .with_for_update()
    )
    if existing is not None:
        raise ActionAuthorizationError("La decisión ya tiene una acción")
    containment_id = token_urlsafe(32)
    ttl_min = decision.ttl_min or DEFAULT_TTL_MIN
    if decision.proposed_action == ContainmentAction.BLOCK_IP:
        order = gateway.signer.block(containment_id, _address_to_block(session, alert), ttl_min)
    else:
        order = gateway.signer.isolate(containment_id, _host_to_isolate(session, decision), ttl_min)
    action = Action(
        decision_id=decision.decision_id,
        action_type=decision.proposed_action,
        status="pending",
        command_nonce=containment_id,
        command_timestamp=datetime.now(UTC),
        signature=order.encode("ascii"),
    )
    session.add(action)
    session.flush()
    return action


def _host_to_isolate(session: Session, decision: PolicyDecision) -> str:
    host = session.scalar(
        select(Host).where(Host.host_id == decision.target_host_id).with_for_update()
    )
    if host is None or host.is_protected or not host.is_registered:
        raise ActionAuthorizationError("El host objetivo está protegido o no está registrado")
    if is_contained(session, host.host_id):
        raise ActionAuthorizationError("El host objetivo ya está aislado")
    return str(host.ip_address)


def _address_to_block(session: Session, alert: Alert) -> str:
    ip = str(alert.source_ip)
    registered = session.scalar(
        select(Host.host_id).where(Host.ip_address == ip, Host.is_registered.is_(True))
    )
    if alert.origin_kind != HostKind.EXTERNAL or registered is not None:
        raise ActionAuthorizationError("La dirección de origen no es externa")
    if is_blocked(session, ip):
        raise ActionAuthorizationError("La dirección de origen ya está bloqueada")
    return ip


def release_action(
    session: Session, action_id: int, gateway: ContainmentGateway, user_id: int
) -> Action | None:
    """Libera una contención activa a petición de un administrador.

    Si falla, la contención sigue activa y puede reintentarse. Liberar una acción ya liberada
    no tiene efecto.
    """
    with session.begin():
        action = _lock(session, action_id)
        if action is None or action.status == "released":
            return action
        containment_id = _active_containment(action)
    try:
        status = gateway.client.send(gateway.signer.release(containment_id))
    except ContainmentError:
        with session.begin():
            _audit(session, "action_release_failed", action_id, user_id)
        raise
    with session.begin():
        return apply_status(session, action_id, status, user_id)


def keep_action(
    session: Session, action_id: int, gateway: ContainmentGateway, user_id: int
) -> Action | None:
    """Mantiene la contención hasta su liberación manual, anulando el TTL.

    Decide el servicio: si el plazo venció antes de recibir la orden, el equipo ya está libre.
    """
    with session.begin():
        action = _lock(session, action_id)
        if action is None:
            return None
        containment_id = _active_containment(action)
    status = gateway.client.send(gateway.signer.keep(containment_id))
    with session.begin():
        action = apply_status(session, action_id, status, user_id)
    if status.state != "isolated":
        raise ActionAuthorizationError("La contención ya había terminado")
    return action


def apply_status(
    session: Session,
    action_id: int,
    status: ContainmentStatus,
    user_id: int | None = None,
) -> Action:
    """Refleja en la acción y su alerta el estado que informa el servicio.

    Aplicar dos veces el mismo estado no tiene efecto, por lo que una ruta y el monitor pueden
    coincidir. ``user_id`` identifica a quien ordenó el cambio.
    """
    action = _lock(session, action_id)
    alert_id = session.get(PolicyDecision, action.decision_id).alert_id

    if action.status == "pending":
        if status.state == "failed":
            fail_action(session, action_id, status.error or "El aislamiento falló")
        elif status.isolated_at is not None:
            action.status = "executed"
            action.executed_at = status.isolated_at
            action.expires_at = status.expires_at
            action.result = _describe(status)
            _audit(session, "action_executed", action_id)
            transition_alert(session, alert_id, "contained", "Contención ejecutada correctamente")

    if action.status == "executed":
        if status.state in _CLOSED:
            event_type, reason = _CLOSED[status.state]
            action.status = "released"
            action.released_at = status.closed_at
            action.expires_at = None
            action.result = f"{_describe(status)}; {status.state}=true"
            _audit(session, event_type, action_id, user_id)
            transition_alert(session, alert_id, "reverted", reason, changed_by=user_id)
        elif status.state == "isolated":
            # El vencimiento solo puede anularse: un estado leído antes no debe reponerlo.
            if action.expires_at is not None and status.expires_at is None:
                action.expires_at = None
                _audit(session, "action_ttl_disabled", action_id, user_id)
            if status.error:
                _audit_release_failure_once(session, action_id)
    session.flush()
    return action


def fail_action(session: Session, action_id: int, reason: str) -> None:
    """Da por fallida una acción pendiente; un administrador puede ordenar otra."""
    action = _lock(session, action_id)
    if action.status != "pending":
        return
    action.status = "failed"
    action.result = reason
    _audit(session, "action_failed", action_id)
    session.flush()


def is_simulated(action: Action) -> bool | None:
    """Indica si la acción se ejecutó en modo simulado; ``None`` si no llegó a ejecutarse."""
    if action.executed_at is None:
        return None
    result = action.result or ""
    return "container=" not in result and "firewall=" not in result


def _describe(status: ContainmentStatus) -> str:
    if status.simulated:
        target = "dry_run: simulada"
    elif status.kind == "block":
        target = "firewall=bloqueada"
    else:
        target = f"container={status.container_id}"
    return f"{target}; target_ip={status.ip}; ttl_min={status.ttl_min}"


def _lock(session: Session, action_id: int) -> Action | None:
    # populate_existing: la sesión puede conservar el estado anterior a la llamada al servicio.
    return session.scalar(
        select(Action)
        .where(Action.action_id == action_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _active_containment(action: Action) -> str:
    if action.status != "executed" or action.command_nonce is None:
        raise ActionAuthorizationError("La acción no está activa")
    return action.command_nonce


def _audit(session: Session, event_type: str, action_id: int, user_id: int | None = None) -> None:
    session.add(
        AuditEvent(
            user_id=user_id,
            event_type=event_type,
            entity_type="action",
            entity_id=str(action_id),
        )
    )


def _audit_release_failure_once(session: Session, action_id: int) -> None:
    """Registra el primer fallo al liberar; el servicio lo reintenta en cada revisión."""
    reported = session.scalar(
        select(AuditEvent.audit_id)
        .where(
            AuditEvent.event_type == "action_release_failed",
            AuditEvent.entity_id == str(action_id),
            AuditEvent.user_id.is_(None),
        )
        .limit(1)
    )
    if reported is None:
        _audit(session, "action_release_failed", action_id)
