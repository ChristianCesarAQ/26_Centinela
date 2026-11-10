"""Persistencia transaccional de acciones autorizadas."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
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
from app.db.repository import transition_alert

from .contracts import ActionCommand, ActionCommandType, SignedActionCommand
from .execution import ActionExecutionError, ExecutionResult, SignedCommandExecutor
from .signing import CommandSigner


class ActionAuthorizationError(ValueError):
    """La decisión no permite crear o repetir una acción."""


class ActionReleaseError(RuntimeError):
    """Una acción expirada no pudo revertirse"""


def create_signed_action(
    session: Session,
    decision_id: int,
    signer: CommandSigner,
    clock=lambda: datetime.now(timezone.utc),
    allow_reviewed: bool = False,
) -> tuple[Action, object]:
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
        raise ActionAuthorizationError(
            "La decisión no autoriza ejecución autónoma")
    alert = session.get(Alert, decision.alert_id)
    if alert is None or alert.status != "approved":
        raise ActionAuthorizationError(
            "La alerta no está aprobada para ejecución")
    existing = session.scalar(
        select(Action)
        .where(Action.decision_id == decision_id)
        .with_for_update()
    )
    if existing is not None:
        raise ActionAuthorizationError("La decisión ya tiene una acción")
    host = session.get(Host, decision.target_host_id)
    if host is None or host.is_protected:
        raise ActionAuthorizationError(
            "El host objetivo está protegido o no existe")
    issued_at = clock().astimezone(timezone.utc)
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
    """Ejecuta una acción pendiente y sincroniza su resultado con PostgreSQL.

    El llamador debe confirmar la sesión incluso cuando captura
    ``ActionExecutionError`` para conservar el estado ``failed``.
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
        raise ActionAuthorizationError(
            "La firma no coincide con la acción persistida")

    try:
        result = executor.execute(signed_command)
    except ActionExecutionError as error:
        action.status = "failed"
        action.result = str(error)
        session.add(AuditEvent(
            event_type="action_failed",
            entity_type="action",
            entity_id=str(action.action_id),
        ))
        session.flush()
        raise

    action.status = "executed"
    action.executed_at = result.executed_at
    action.result = result.result
    session.add(AuditEvent(
        event_type="action_executed",
        entity_type="action",
        entity_id=str(action.action_id),
    ))
    transition_alert(
        session,
        command.alert_id,
        "contained",
        "Contención MCP ejecutada correctamente",
    )
    session.flush()
    return result


def release_expired_actions(
    session: Session,
    releaser,
    clock=lambda: datetime.now(timezone.utc),
) -> int:
    """Revierte acciones ejecutadas cuyo TTL terminó.

    La acción permanece ``executed`` si el adaptador no logra revertirla, para
    que el siguiente ciclo pueda reintentarlo sin ocultar el fallo.
    """
    now = clock().astimezone(timezone.utc)
    actions = session.scalars(
        select(Action)
        .join(PolicyDecision, PolicyDecision.decision_id == Action.decision_id)
        .where(Action.status == "executed")
        .with_for_update()
    ).all()
    released = 0
    for action in actions:
        decision = session.get(PolicyDecision, action.decision_id)
        if decision is None or decision.ttl_min is None or action.executed_at is None:
            continue
        executed_at = action.executed_at.astimezone(timezone.utc)
        if now < executed_at + timedelta(minutes=decision.ttl_min):
            continue
        host = session.get(Host, decision.target_host_id)
        if host is None:
            raise ActionReleaseError(
                f"No existe el host de la acción {action.action_id}"
            )
        container_id = None
        if action.result:
            match = re.search(r"(?:^|; )container=([^;]+)", action.result)
            container_id = match.group(1) if match else None
        try:
            result = releaser.release_host(str(host.ip_address), container_id)
        except ActionExecutionError as error:
            action.result = f"release_failed: {error}"
            session.add(AuditEvent(
                event_type="action_release_failed",
                entity_type="action",
                entity_id=str(action.action_id),
            ))
            continue
        action.status = "released"
        action.released_at = now
        action.result = result
        session.add(AuditEvent(
            event_type="action_released",
            entity_type="action",
            entity_id=str(action.action_id),
        ))
        transition_alert(
            session,
            decision.alert_id,
            "reverted",
            "TTL de contención expirado; host liberado",
        )
        released += 1
    session.flush()
    return released
