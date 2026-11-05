"""Ejecución controlada de acciones MCP y protección contra replay."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import os
from typing import Protocol

from .contracts import ActionCommand, ActionCommandType
from .signing import CommandSigner, InvalidCommandSignature


class ActionExecutionError(RuntimeError):
    """La acción no pudo ejecutarse o no estaba autorizada."""


class QuarantineExecutor(Protocol):
    def quarantine_host(self, target_ip: str, ttl_min: int) -> str:
        """Aísla un host y devuelve un resumen del resultado."""


@dataclass(frozen=True)
class ExecutionResult:
    action_type: ActionCommandType
    result: str
    executed_at: datetime


class SignedCommandExecutor:
    """Valida un comando firmado y lo entrega al adaptador permitido."""

    def __init__(
        self,
        signer: CommandSigner,
        quarantine: QuarantineExecutor,
        clock=lambda: datetime.now(timezone.utc),
    ) -> None:
        self._signer = signer
        self._quarantine = quarantine
        self._clock = clock

    def execute(self, signed_command) -> ExecutionResult:
        try:
            command = self._signer.verify(signed_command)
        except (InvalidCommandSignature, ValueError) as error:
            raise ActionExecutionError("Comando MCP no autenticado") from error
        now = self._clock()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        now = now.astimezone(timezone.utc)
        issued_at = command.issued_at.astimezone(timezone.utc)
        expires_at = command.expires_at.astimezone(timezone.utc)
        if now < issued_at or now >= expires_at:
            raise ActionExecutionError("Comando MCP fuera de su ventana de validez")
        if command.action_type is not ActionCommandType.QUARANTINE_HOST:
            raise ActionExecutionError("Tipo de acción MCP no permitido")
        result = self._quarantine.quarantine_host(
            command.target_ip,
            command.ttl_min,
        )
        return ExecutionResult(
            action_type=command.action_type,
            result=result,
            executed_at=now,
        )


class DryRunQuarantineExecutor:
    """Adaptador seguro para pruebas: nunca modifica redes ni contenedores."""

    def quarantine_host(self, target_ip: str, ttl_min: int) -> str:
        return f"dry_run: quarantine_host({target_ip}, ttl_min={ttl_min})"


class DockerQuarantineExecutor:
    """Aísla un contenedor de vlan-corp y lo conecta a vlan-quarantine."""

    def __init__(
        self,
        client,
        corporate_network: str = "vlan-corp",
        quarantine_network: str = "vlan-quarantine",
    ) -> None:
        self._client = client
        self._corporate_network = corporate_network
        self._quarantine_network = quarantine_network

    def quarantine_host(self, target_ip: str, ttl_min: int) -> str:
        matches = []
        for container in self._client.containers.list():
            networks = container.attrs.get("NetworkSettings", {}).get("Networks", {})
            if self._corporate_network not in networks:
                continue
            if networks[self._corporate_network].get("IPAddress") == target_ip:
                matches.append(container)
        if len(matches) != 1:
            raise ActionExecutionError(
                "No se encontró exactamente un contenedor para el host objetivo"
            )
        container = matches[0]
        corporate = self._client.networks.get(self._corporate_network)
        quarantine = self._client.networks.get(self._quarantine_network)
        corporate.disconnect(container)
        quarantine.connect(container)
        return f"container={container.id}; ttl_min={ttl_min}"


def quarantine_executor_from_env(docker_client):
    """Selecciona dry-run por defecto y evita acciones reales accidentales."""
    if os.environ.get("MCP_DRY_RUN", "true").strip().casefold() == "true":
        return DryRunQuarantineExecutor()
    return DockerQuarantineExecutor(docker_client)
