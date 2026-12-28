"""Verificación de comandos firmados y adaptadores que aplican la contención.

Este módulo comprueba la firma y la vigencia del comando. El uso único lo garantiza
``execute_persisted_action``, que vincula el nonce con una acción pendiente.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from app.config import ContainmentSettings

from .contracts import ActionCommandType
from .signing import CommandSigner, InvalidCommandSignature

log = logging.getLogger("app.mcp.execution")


class ActionExecutionError(RuntimeError):
    """El comando fue rechazado o el adaptador no pudo completar la operación."""


class QuarantineExecutor(Protocol):
    """Mecanismo capaz de aislar un host y de devolverlo a la red corporativa."""

    def quarantine_host(self, target_ip: str, ttl_min: int) -> str:
        """Aísla el host y devuelve un resumen que se conserva con la acción."""

    def release_host(self, target_ip: str, container_id: str | None = None) -> str:
        """Reincorpora el host a la red corporativa.

        ``container_id`` identifica al host mientras dura la cuarentena, cuando su IP
        ya no es la del inventario. Es None si la contención fue simulada.
        """

    def is_isolated(self, container_id: str | None) -> bool:
        """Indica si la contención registrada sigue vigente en la red."""


@dataclass(frozen=True)
class ExecutionResult:
    action_type: ActionCommandType
    result: str
    executed_at: datetime


class SignedCommandExecutor:
    """Única vía hacia el adaptador: exige firma válida, vigencia y acción permitida."""

    def __init__(
        self,
        signer: CommandSigner,
        quarantine: QuarantineExecutor,
        clock=lambda: datetime.now(UTC),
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
            now = now.replace(tzinfo=UTC)
        now = now.astimezone(UTC)
        issued_at = command.issued_at.astimezone(UTC)
        expires_at = command.expires_at.astimezone(UTC)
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
    """Simula la contención sin consultar ni modificar redes o contenedores."""

    def quarantine_host(self, target_ip: str, ttl_min: int) -> str:
        return f"dry_run: quarantine_host({target_ip}, ttl_min={ttl_min})"

    def release_host(self, target_ip: str, container_id: str | None = None) -> str:
        if container_id is not None:
            # Darla por liberada dejaría al host en cuarentena sin que nadie lo supiera.
            raise ActionExecutionError(
                "El host está aislado de verdad y el modo simulado no puede liberarlo"
            )
        return f"dry_run: release_host({target_ip})"

    def is_isolated(self, container_id: str | None) -> bool:
        return True


class DockerQuarantineExecutor:
    """Traslada contenedores entre la red corporativa y la de cuarentena.

    Cada cambio se contrasta con el estado que informa Docker. Si el resultado no es el
    esperado, se restaura la red anterior y se notifica el fallo: un host nunca se da
    por aislado sin haberlo comprobado.
    """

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
            raise ActionExecutionError("El ejecutor Docker no tiene cliente Docker configurado")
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
            raise ActionExecutionError("No se pudo inspeccionar los contenedores Docker") from error
        if len(matches) != 1:
            raise ActionExecutionError(
                "No se encontró exactamente un contenedor para el host objetivo"
            )
        container = matches[0]
        extra = _attached_networks(container) - {self._corporate_network, self._quarantine_network}
        if extra:
            # El host seguiría siendo accesible por esas redes. Se rechaza sin modificarlo
            # antes que declarar una cuarentena incompleta.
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
        if container_id is None:
            return f"release_host({target_ip}): la contención era simulada"
        corporate, quarantine = self._require_client()
        container = self._find(container_id)
        if container is None:
            raise ActionExecutionError("El contenedor de la acción ya no existe")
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
        # Un contenedor sin redes procede de un traslado interrumpido y se recupera. Si
        # está en otra red, su estado es ajeno a la contención y no se modifica.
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

    def is_isolated(self, container_id: str | None) -> bool:
        if container_id is None:
            return False
        self._require_client()
        container = self._find(container_id)
        try:
            return container is not None and self._corporate_network not in _attached_networks(
                container
            )
        except Exception as error:
            raise ActionExecutionError("No se pudo consultar la red del contenedor") from error

    def _find(self, container_id: str):
        """Busca el contenedor aislado; devuelve None solo si Docker confirma que no existe."""
        # Importación diferida: la simulación no necesita el SDK.
        from docker.errors import NotFound

        try:
            return self._client.containers.get(container_id)
        except NotFound:
            return None
        except Exception as error:
            raise ActionExecutionError("No se pudo consultar el contenedor en Docker") from error

    @staticmethod
    def _verify_only_in(container, network: str) -> None:
        """Exige que Docker sitúe al contenedor en la red indicada y en ninguna otra."""
        attached = _attached_networks(container)
        if attached != {network}:
            raise RuntimeError(
                f"Estado de red inesperado: {sorted(attached)}; se esperaba {network}"
            )

    @staticmethod
    def _restore(container, leave, back_to, address=None) -> None:
        """Revierte un traslado incompleto sin ocultar el error que lo provocó.

        Parte de las redes que informa Docker y aísla el fallo de cada paso: no poder
        abandonar una red no debe impedir que el host recupere la anterior. Los errores
        se registran, pero no se lanzan, porque el llamador ya propaga la causa original.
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
                    container.id,
                    back_name,
                )


def _attached_networks(container) -> set[str]:
    """Consulta en Docker las redes actuales; ``attrs`` conserva una copia antigua."""
    container.reload()
    return set(container.attrs.get("NetworkSettings", {}).get("Networks") or {})


def _fixed_address(target_ip: str) -> dict[str, str]:
    """Parámetros para que el host recupere en vlan-corp la IP del inventario.

    Sin una dirección explícita Docker asignaría otra y el sistema dejaría de reconocer
    al host como registrado.
    """
    key = "ipv6_address" if ":" in target_ip else "ipv4_address"
    return {key: target_ip}


def _connect_docker():
    # Importación diferida: la simulación no necesita el SDK ni acceso a Docker.
    import docker

    try:
        return docker.from_env()
    except docker.errors.DockerException as error:
        raise ValueError("Docker no está disponible para la contención") from error


def quarantine_executor_from_env(connect=_connect_docker) -> QuarantineExecutor:
    """Elige el adaptador según ``MCP_DRY_RUN``.

    La contención real exige el valor ``false`` explícito. Si la variable falta se
    simula, y cualquier otro valor es un error de configuración: una errata nunca debe
    decidir si se modifica la red. ``connect`` solo se invoca para la contención real.
    """
    settings = ContainmentSettings()
    if settings.dry_run:
        return DryRunQuarantineExecutor()
    return DockerQuarantineExecutor(
        connect(), settings.corporate_network, settings.quarantine_network
    )
