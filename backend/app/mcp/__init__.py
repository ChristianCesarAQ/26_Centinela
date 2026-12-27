"""Contención de hosts: contratos, firma, ejecución y ciclo de vida de las acciones."""

from .contracts import ActionCommand, ActionCommandType, SignedActionCommand
from .actions import (
    ActionAuthorizationError,
    ActionReleaseError,
    create_signed_action,
    execute_persisted_action,
    keep_action,
    release_expired_actions,
    release_action,
)
from .execution import (
    ActionExecutionError,
    DockerQuarantineExecutor,
    DryRunQuarantineExecutor,
    ExecutionResult,
    SignedCommandExecutor,
    quarantine_executor_from_env,
)
from .signing import CommandSigner, InvalidCommandSignature

__all__ = [
    "ActionCommand",
    "ActionCommandType",
    "ActionAuthorizationError",
    "ActionExecutionError",
    "ActionReleaseError",
    "CommandSigner",
    "DockerQuarantineExecutor",
    "DryRunQuarantineExecutor",
    "ExecutionResult",
    "InvalidCommandSignature",
    "SignedActionCommand",
    "SignedCommandExecutor",
    "create_signed_action",
    "execute_persisted_action",
    "keep_action",
    "release_expired_actions",
    "release_action",
    "quarantine_executor_from_env",
]
