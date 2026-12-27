"""Servidor MCP que expone la ejecución de contenciones previamente autorizadas.

La herramienta recibe referencias (decisión, nonce y firma), nunca un objetivo. El
comando se reconstruye desde PostgreSQL, de modo que un cliente no puede redirigir
la contención hacia otro host.
"""

from __future__ import annotations

import os
from datetime import timedelta

from mcp.server.fastmcp import FastMCP
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import get_engine
from app.db.models import Action, Host, PolicyDecision

from .actions import ActionAuthorizationError, execute_persisted_action
from .contracts import ActionCommand, ActionCommandType, SignedActionCommand
from .execution import (
    ActionExecutionError,
    SignedCommandExecutor,
    quarantine_executor_from_env,
)
from .signing import CommandSigner

mcp = FastMCP(
    "centinela-containment",
    instructions=(
        "Ejecuta únicamente acciones de contención pendientes y autorizadas "
        "por el PolicyEngine."
    ),
)


def _pending_command(
    session: Session,
    decision_id: int,
    nonce: str,
    signature: str,
) -> SignedActionCommand:
    """Reconstruye, a partir de los datos persistidos, el comando que se firmó.

    Cualquier diferencia con el original invalida la firma en la verificación.
    """
    action = session.scalar(
        select(Action)
        .join(PolicyDecision, PolicyDecision.decision_id == Action.decision_id)
        .join(Host, Host.host_id == PolicyDecision.target_host_id)
        .where(
            Action.decision_id == decision_id,
            Action.command_nonce == nonce,
            Action.status == "pending",
        )
        .with_for_update()
    )
    if action is None:
        raise ActionAuthorizationError("No existe una acción MCP pendiente")
    decision = session.get(PolicyDecision, decision_id)
    if decision is None or decision.target_host_id is None:
        raise ActionAuthorizationError("La decisión no tiene un host objetivo")
    host = session.get(Host, decision.target_host_id)
    if host is None or action.command_timestamp is None:
        raise ActionAuthorizationError("La acción no tiene un objetivo válido")
    alert_id = decision.alert_id
    command = ActionCommand(
        action_type=ActionCommandType(action.action_type),
        decision_id=decision_id,
        alert_id=alert_id,
        target_host_id=decision.target_host_id,
        target_ip=str(host.ip_address),
        ttl_min=decision.ttl_min or 30,
        nonce=nonce,
        issued_at=action.command_timestamp,
        expires_at=action.command_timestamp +
        timedelta(minutes=decision.ttl_min or 30),
    )
    return SignedActionCommand(command=command, signature=signature)


@mcp.tool(name="quarantine_host")
def quarantine_host(decision_id: int, nonce: str, signature: str) -> dict[str, str]:
    """Ejecuta una cuarentena pendiente; el objetivo se obtiene de PostgreSQL."""
    docker_client = None
    if os.environ.get("MCP_DRY_RUN", "true").strip().casefold() != "true":
        import docker

        docker_client = docker.from_env()
    signer = CommandSigner.from_env()
    executor = SignedCommandExecutor(
        signer,
        quarantine_executor_from_env(docker_client),
    )
    with Session(get_engine()) as session:
        with session.begin():
            signed = _pending_command(session, decision_id, nonce, signature)
            result = execute_persisted_action(session, signed, executor)
    return {
        "status": "executed",
        "action_type": result.action_type.value,
        "result": result.result,
    }


def main() -> None:
    mcp.run(transport=os.environ.get("MCP_TRANSPORT", "stdio"))


if __name__ == "__main__":
    main()
