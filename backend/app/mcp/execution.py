"""Ejecución controlada de acciones MCP y protección contra replay."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import os
from typing import Protocol

from .contracts import ActionCommand, ActionCommandType
from .signing import CommandSigner, InvalidCommandSignature

log = logging.getLogger("app.mcp.execution")


class ActionExecutionError(RuntimeError):
    """La acción no pudo ejecutarse o no estaba autorizada."""


class QuarantineExecutor(Protocol):
    def quarantine_host(self, target_ip: str, ttl_min: int) -> str:
        """Aísla un host y devuelve un resumen del resultado."""

    def release_host(self, target_ip: str, container_id: str | None = None) -> str:
        """Devuelve un host de la red de cuarentena a la red corporativa."""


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

    def release_host(self, target_ip: str, container_id: str | None = None) -> str:
        return f"dry_run: release_host({target_ip})"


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

    def _require_client(self):
        if self._client is None:
            raise ActionExecutionError(
                "El ejecutor Docker no tiene cliente Docker configurado"
            )
        try:
            corporate = self._client.networks.get(self._corporate_network)
            quarantine = self._client.networks.get(self._quarantine_network)
        except Exception as error:
            raise ActionExecutionError(
                "No se pudieron resolver las redes Docker de contención"
            ) from error
        return corporate, quarantine

    def quarantine_host(self, target_ip: str, ttl_min: int) -> str:
        corporate, quarantine = self._require_client()
        try:
            matches = []
            for container in self._client.containers.list():
                networks = container.attrs.get("NetworkSettings", {}).get("Networks", {})
                if self._corporate_network not in networks:
                    continue
                if networks[self._corporate_network].get("IPAddress") == target_ip:
                    matches.append(container)
        except Exception as error:
            raise ActionExecutionError(
                "No se pudo inspeccionar los contenedores Docker"
            ) from error
        if len(matches) != 1:
            raise ActionExecutionError(
                "No se encontró exactamente un contenedor para el host objetivo"
            )
        container = matches[0]
        extra = _attached_networks(container) - {
            self._corporate_network, self._quarantine_network}
        if extra:
            # Por esas redes el host seguiría comunicado: no sería una cuarentena.
            raise ActionExecutionError(
                "El host está conectado a otras redes y no quedaría aislado: "
                + ", ".join(sorted(extra))
            )
        try:
            corporate.disconnect(container)
            if self._quarantine_network not in _attached_networks(container):
                quarantine.connect(container)
            self._verify_only_in(container, self._quarantine_network)
        except Exception as error:
            self._restore(
                container,
                leave=(self._quarantine_network, quarantine),
                back_to=(self._corporate_network, corporate),
                address=_fixed_address(target_ip),
            )
            raise ActionExecutionError(
                "La cuarentena Docker no pudo completarse de forma segura"
            ) from error
        return f"container={container.id}; target_ip={target_ip}; ttl_min={ttl_min}"

    def release_host(self, target_ip: str, container_id: str | None = None) -> str:
        corporate, quarantine = self._require_client()
        if container_id is not None:
            try:
                from docker.errors import NotFound
            except ModuleNotFoundError:
                NotFound = None
            try:
                matches = [self._client.containers.get(container_id)]
            except Exception as error:
                if NotFound is None or not isinstance(error, NotFound):
                    raise
                raise ActionExecutionError(
                    "El contenedor de la acción ya no existe"
                ) from error
        else:
            matches = []
            try:
                for container in self._client.containers.list():
                    networks = container.attrs.get("NetworkSettings", {}).get("Networks", {})
                    if self._quarantine_network not in networks:
                        continue
                    if networks[self._quarantine_network].get("IPAddress") == target_ip:
                        matches.append(container)
            except Exception as error:
                raise ActionExecutionError(
                    "No se pudo inspeccionar los contenedores Docker"
                ) from error
        if len(matches) != 1:
            raise ActionExecutionError(
                "No se encontró exactamente un contenedor en cuarentena para el host"
            )
        container = matches[0]
        networks = container.attrs.get("NetworkSettings", {}).get("Networks", {})
        if (
            self._corporate_network in networks
            and networks[self._corporate_network].get("IPAddress") == target_ip
        ):
            if self._quarantine_network in networks:
                try:
                    quarantine.disconnect(container)
                except Exception as error:
                    raise ActionExecutionError(
                        "No se pudo completar la liberación del contenedor"
                    ) from error
            return f"container={container.id}; released=true"
        # Sin ninguna red es una operación anterior que quedó a medias: se recupera.
        if networks and self._quarantine_network not in networks:
            raise ActionExecutionError("El contenedor objetivo no está en cuarentena")
        try:
            if self._quarantine_network in networks:
                quarantine.disconnect(container)
            corporate.connect(container, **_fixed_address(target_ip))
            self._verify_only_in(container, self._corporate_network)
        except Exception as error:
            self._restore(
                container,
                leave=(self._corporate_network, corporate),
                back_to=(self._quarantine_network, quarantine),
            )
            raise ActionExecutionError(
                "La reversión Docker no pudo completarse de forma segura"
            ) from error
        return f"container={container.id}; released=true"

    @staticmethod
    def _verify_only_in(container, network: str) -> None:
        """Comprueba el estado real en Docker en lugar de suponer que se aplicó."""
        attached = _attached_networks(container)
        if attached != {network}:
            raise RuntimeError(
                f"Estado de red inesperado: {sorted(attached)}; se esperaba {network}")

    @staticmethod
    def _restore(container, leave, back_to, address=None) -> None:
        """Deshace un cambio parcial sin ocultar el error que lo provocó.

        Parte del estado real y trata cada paso por separado: desconectar una red
        a la que el host no llegó a unirse falla, y eso no debe impedir que
        recupere la anterior.
        """
        leave_name, leave_network = leave
        back_name, back_network = back_to
        try:
            attached = _attached_networks(container)
        except Exception:
            log.exception("No se pudo leer la red de %s; se intenta restaurar", container.id)
            attached = {leave_name}
        if leave_name in attached:
            try:
                leave_network.disconnect(container)
            except Exception:
                log.exception("No se pudo sacar a %s de %s", container.id, leave_name)
        if back_name not in attached:
            try:
                back_network.connect(container, **(address or {}))
            except Exception:
                log.exception(
                    "El contenedor %s no pudo volver a %s: revisar su red a mano",
                    container.id, back_name)


def _attached_networks(container) -> set[str]:
    """Redes a las que Docker tiene conectado el contenedor en este momento."""
    container.reload()
    return set(container.attrs.get("NetworkSettings", {}).get("Networks") or {})


def _fixed_address(target_ip: str) -> dict[str, str]:
    """El host debe volver a vlan-corp con la IP que registra el inventario.

    Sin esto Docker le asigna otra dirección y el inventario deja de reconocerlo.
    """
    key = "ipv6_address" if ":" in target_ip else "ipv4_address"
    return {key: target_ip}


def quarantine_executor_from_env(docker_client):
    """Selecciona dry-run por defecto y evita acciones reales accidentales."""
    configured = os.environ.get("MCP_DRY_RUN", "true").strip().casefold()
    if configured == "true":
        return DryRunQuarantineExecutor()
    if configured != "false":
        raise ValueError("MCP_DRY_RUN debe ser exactamente true o false")
    if docker_client is None:
        raise ValueError(
            "Docker client es obligatorio cuando MCP_DRY_RUN=false"
        )
    return DockerQuarantineExecutor(docker_client)
