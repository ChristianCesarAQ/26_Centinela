"""Ciclo de vida de las acciones de contención: creación, ejecución y liberación.

Las operaciones que cambian el estado de una acción bloquean su fila
(``SELECT ... FOR UPDATE``), de modo que la API y el proceso de TTL no puedan actuar
a la vez sobre la misma contención. Ninguna confirma la transacción: el límite
transaccional pertenece al llamador.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Action,
    Alert,
    AuditEvent,
    DecisionReview,
    Host,
    PolicyDecision,
)
from app.db.repository import is_contained, transition_alert

from .contracts import ActionCommand, ActionCommandType, SignedActionCommand
from .execution import ActionExecutionError, ExecutionResult, SignedCommandExecutor
from .signing import CommandSigner

log = logging.getLogger("app.mcp.actions")


class ActionAuthorizationError(ValueError):
    """El estado de la decisión, la alerta o la acción no permite la operación."""


def create_signed_action(
    session: Session,
    decision_id: int,
    signer: CommandSigner,
    clock=lambda: datetime.now(UTC),
    allow_reviewed: bool = False,
) -> tuple[Action, object]:
    """Registra una acción pendiente y devuelve el comando firmado que la autoriza.

    Vuelve a comprobar la autorización contra PostgreSQL en lugar de confiar en el
    llamador: la decisión debe ser autónoma o, con ``allow_reviewed``, contar con una
    revisión humana aprobada. Una decisión solo admite otra acción si la anterior falló, y
    un host protegido o ajeno al inventario nunca puede ser su objetivo.
    """
    decision = session.scalar(
        select(PolicyDecision)
        .join(Host, Host.host_id == PolicyDecision.target_host_id)
        .join(Alert, Alert.alert_id == PolicyDecision.alert_id)
        .where(PolicyDecision.decision_id == decision_id)
        .with_for_update()
    )
    if decision is None:
        raise ActionAuthorizationError("Decisión u host objetivo inexistente")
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
    host = session.get(Host, decision.target_host_id)
    if host is None or host.is_protected or not host.is_registered:
        raise ActionAuthorizationError("El host objetivo está protegido o no está registrado")
    if is_contained(session, host.host_id):
        raise ActionAuthorizationError("El host objetivo ya está aislado")
    issued_at = clock().astimezone(UTC)
    ttl_min = decision.ttl_min or 30
    command = ActionCommand(
        action_type=ActionCommandType.QUARANTINE_HOST,
        decision_id=decision.decision_id,
        alert_id=decision.alert_id,
        target_host_id=host.host_id,
        target_ip=str(host.ip_address),
        ttl_min=ttl_min,
        nonce=token_urlsafe(32)[:43],
        issued_at=issued_at,
        expires_at=issued_at + timedelta(minutes=ttl_min),
    )
    signed = signer.sign(command)
    action = Action(
        decision_id=decision.decision_id,
        action_type=command.action_type.value,
        status="pending",
        command_nonce=command.nonce,
        command_timestamp=command.issued_at,
        signature=signed.signature.encode("ascii"),
    )
    session.add(action)
    session.flush()
    return action, signed


def execute_persisted_action(
    session: Session,
    signed_command: SignedActionCommand,
    executor: SignedCommandExecutor,
) -> ExecutionResult:
    """Ejecuta una acción pendiente y refleja el resultado en PostgreSQL.

    Exigir el estado ``pending`` hace que cada comando sea de un solo uso: repetir un
    comando con firma válida no vuelve a ejecutar la contención.

    Si se propaga ``ActionExecutionError``, el llamador debe confirmar igualmente la
    transacción; de lo contrario se perdería el estado ``failed`` y su auditoría.
    """
    command = signed_command.command
    action = session.scalar(
        select(Action)
        .join(PolicyDecision, PolicyDecision.decision_id == Action.decision_id)
        .where(
            Action.command_nonce == command.nonce,
            PolicyDecision.decision_id == command.decision_id,
        )
        .with_for_update()
    )
    if action is None:
        raise ActionAuthorizationError("La acción pendiente no existe")
    if action.status != "pending":
        raise ActionAuthorizationError("La acción ya fue procesada")
    if action.signature != signed_command.signature.encode("ascii"):
        raise ActionAuthorizationError("La firma no coincide con la acción persistida")

    try:
        result = executor.execute(signed_command)
    except ActionExecutionError as error:
        action.status = "failed"
        action.result = str(error)
        session.add(
            AuditEvent(
                event_type="action_failed",
                entity_type="action",
                entity_id=str(action.action_id),
            )
        )
        session.flush()
        raise

    action.status = "executed"
    action.executed_at = result.executed_at
    action.expires_at = result.executed_at + timedelta(minutes=command.ttl_min)
    action.result = result.result
    session.add(
        AuditEvent(
            event_type="action_executed",
            entity_type="action",
            entity_id=str(action.action_id),
        )
    )
    transition_alert(
        session,
        command.alert_id,
        "contained",
        "Contención MCP ejecutada correctamente",
    )
    session.flush()
    return result


def release_action(
    session: Session,
    action_id: int,
    releaser,
    user_id: int,
    clock=lambda: datetime.now(UTC),
) -> tuple[Action | None, ActionExecutionError | None]:
    """Libera una contención activa a petición de un administrador.

    Un fallo del adaptador se devuelve en lugar de lanzarse, para que el llamador
    pueda confirmar el evento de auditoría. La acción permanece ``executed`` y admite
    un nuevo intento. Liberar una acción ya liberada no tiene efecto.
    """
    action = session.scalar(select(Action).where(Action.action_id == action_id).with_for_update())
    if action is None:
        return None, None
    if action.status == "released":
        return action, None
    if action.status != "executed":
        raise ActionAuthorizationError("La acción no está activa")

    decision = session.get(PolicyDecision, action.decision_id)
    if decision is None:
        raise ActionAuthorizationError("La decisión de la acción no existe")
    alert = session.scalar(
        select(Alert).where(Alert.alert_id == decision.alert_id).with_for_update()
    )
    if alert is None or alert.status != "contained":
        raise ActionAuthorizationError("La alerta no está en contención")
    host = session.get(Host, decision.target_host_id)
    if host is None:
        raise ActionAuthorizationError("El host de la acción no existe")

    now = clock().astimezone(UTC)
    container_id = _container_id(action.result)
    try:
        result = releaser.release_host(str(host.ip_address), container_id)
    except ActionExecutionError as error:
        session.add(
            AuditEvent(
                user_id=user_id,
                event_type="action_release_failed",
                entity_type="action",
                entity_id=str(action.action_id),
            )
        )
        session.flush()
        return action, error

    _mark_action_released(
        session,
        action,
        decision,
        alert,
        result,
        now,
        user_id=user_id,
        event_type="action_manually_released",
        reason="Contención liberada manualmente por un administrador",
    )
    return action, None


def keep_action(
    session: Session,
    action_id: int,
    user_id: int,
    clock=lambda: datetime.now(UTC),
) -> Action | None:
    """Mantiene la contención hasta su liberación manual, anulando el TTL.

    Se rechaza si el TTL ya venció: en ese punto la liberación corresponde al proceso
    de reversión y aceptarla crearía una carrera entre ambos.
    """
    action = session.scalar(select(Action).where(Action.action_id == action_id).with_for_update())
    if action is None:
        return None
    if action.status != "executed":
        raise ActionAuthorizationError("La acción no está activa")

    now = clock().astimezone(UTC)
    if action.expires_at is not None and action.expires_at <= now:
        raise ActionAuthorizationError("El TTL de la acción ya venció")

    decision = session.get(PolicyDecision, action.decision_id)
    if decision is None:
        raise ActionAuthorizationError("La decisión de la acción no existe")
    alert = session.scalar(
        select(Alert).where(Alert.alert_id == decision.alert_id).with_for_update()
    )
    if alert is None or alert.status != "contained":
        raise ActionAuthorizationError("La alerta no está en contención")
    if action.expires_at is None:
        return action

    action.expires_at = None
    session.add(
        AuditEvent(
            user_id=user_id,
            event_type="action_ttl_disabled",
            entity_type="action",
            entity_id=str(action.action_id),
        )
    )
    session.flush()
    return action


def release_expired_actions(
    session: Session,
    releaser,
    clock=lambda: datetime.now(UTC),
) -> int:
    """Libera las contenciones con el TTL vencido y devuelve cuántas se revirtieron.

    Si el adaptador falla, la acción conserva el estado ``executed`` y el siguiente
    ciclo la reintenta. La auditoría recoge el primer fallo y no cada reintento.
    """
    now = clock().astimezone(UTC)
    released = 0
    for action, decision, alert, host in _active_containments(
        session, Action.expires_at.is_not(None), Action.expires_at <= now
    ):
        try:
            result = releaser.release_host(str(host.ip_address), _container_id(action.result))
        except ActionExecutionError as error:
            log.warning("No se pudo liberar la acción %s: %s", action.action_id, error)
            _audit_release_failure_once(session, action)
            continue
        _mark_action_released(
            session,
            action,
            decision,
            alert,
            result,
            now,
            user_id=None,
            event_type="action_released",
            reason="TTL de contención expirado; host liberado",
        )
        released += 1
    session.flush()
    return released


def close_lost_containments(
    session: Session,
    executor,
    clock=lambda: datetime.now(UTC),
) -> int:
    """Cierra las contenciones que ya no están vigentes en la red y devuelve cuántas.

    Un host puede volver a la red sin intervención del sistema, por ejemplo si se recrea
    su contenedor. Mientras constara como aislado, sus ataques solo se registrarían. No se
    vuelve a aislar aquí: requeriría una decisión nueva, que llegará si reincide.
    """
    now = clock().astimezone(UTC)
    closed = 0
    for action, decision, alert, _ in _active_containments(session):
        try:
            if executor.is_isolated(_container_id(action.result)):
                continue
        except ActionExecutionError as error:
            log.warning("No se pudo comprobar la acción %s: %s", action.action_id, error)
            continue
        _mark_action_released(
            session,
            action,
            decision,
            alert,
            f"{action.result}; lost=true",
            now,
            user_id=None,
            event_type="containment_lost",
            reason="El host ya no estaba aislado en la red; contención cerrada",
        )
        closed += 1
    return closed


def _active_containments(session: Session, *filters):
    """Recorre las contenciones activas con su decisión, alerta y host, bloqueadas."""
    actions = session.scalars(
        select(Action).where(Action.status == "executed", *filters).with_for_update()
    ).all()
    for action in actions:
        decision = session.get(PolicyDecision, action.decision_id)
        if decision is None:
            continue
        alert = session.scalar(
            select(Alert).where(Alert.alert_id == decision.alert_id).with_for_update()
        )
        host = session.get(Host, decision.target_host_id)
        if alert is None or alert.status != "contained" or host is None:
            continue
        yield action, decision, alert, host


def _audit_release_failure_once(session: Session, action: Action) -> None:
    reported = session.scalar(
        select(AuditEvent.audit_id)
        .where(
            AuditEvent.event_type == "action_release_failed",
            AuditEvent.entity_id == str(action.action_id),
            AuditEvent.user_id.is_(None),
        )
        .limit(1)
    )
    if reported is None:
        session.add(
            AuditEvent(
                event_type="action_release_failed",
                entity_type="action",
                entity_id=str(action.action_id),
            )
        )


def is_simulated(action: Action) -> bool | None:
    """Indica si la acción se ejecutó en modo simulado; ``None`` si no llegó a ejecutarse."""
    if action.executed_at is None:
        return None
    return _container_id(action.result) is None


def _container_id(result: str | None) -> str | None:
    """Recupera el contenedor aislado a partir del resultado de la ejecución.

    En cuarentena el host tiene otra dirección, por lo que la IP del inventario no
    sirve para localizarlo. Una ejecución simulada no registra contenedor.
    """
    if not result:
        return None
    match = re.search(r"(?:^|; )container=([^;]+)", result)
    return match.group(1) if match else None


def _mark_action_released(
    session: Session,
    action: Action,
    decision: PolicyDecision,
    alert: Alert,
    result: str,
    released_at: datetime,
    *,
    user_id: int | None,
    event_type: str,
    reason: str,
) -> None:
    action.status = "released"
    action.released_at = released_at
    action.expires_at = None
    action.result = result
    session.add(
        AuditEvent(
            user_id=user_id,
            event_type=event_type,
            entity_type="action",
            entity_id=str(action.action_id),
        )
    )
    transition_alert(
        session,
        decision.alert_id,
        "reverted",
        reason,
        changed_by=user_id,
    )
    session.flush()
