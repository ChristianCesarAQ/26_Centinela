"""Mecanismos que aplican la contención en la red.

``DockerNetworks`` traslada contenedores entre la red corporativa y la de cuarentena.
Solo lista contenedores y los conecta o desconecta de esas dos redes: son las únicas
operaciones que admite el filtro del socket (véase docker-compose.yml).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Protocol

log = logging.getLogger("containment.mechanism")


class MechanismError(RuntimeError):
    """No se pudo completar o comprobar un cambio en la red."""


class Mechanism(Protocol):
    def locate(self, ip: str) -> str:
        """Identifica el objetivo de esa dirección si es posible aislarlo por completo.

        En cuarentena el equipo tiene otra dirección, por lo que las demás operaciones
        utilizan este identificador.
        """

    def isolate(self, target: str, ip: str) -> None:
        """Aísla el equipo. Si falla, debe dejarlo en su red."""

    def release(self, target: str, ip: str) -> None:
        """Devuelve el equipo a su red con la misma dirección. Puede repetirse."""

    def is_isolated(self, target: str) -> bool:
        """Comprueba en la red que el equipo sigue aislado."""


class DockerNetworks:
    """Contrasta cada cambio con el estado que informa Docker.

    Un equipo nunca se da por aislado ni por liberado sin haberlo comprobado.
    """

    def __init__(self, connect: Callable[[], object], corporate: str, quarantine: str) -> None:
        self._connect = connect
        self._corporate = corporate
        self._quarantine = quarantine

    def locate(self, ip: str) -> str:
        docker = self._docker()
        try:
            running = docker.containers()
        except Exception as error:
            raise MechanismError("No se pudo consultar Docker") from error
        matches = [
            container
            for container in running
            if _networks(container).get(self._corporate, {}).get("IPAddress") == ip
        ]
        if len(matches) != 1:
            raise MechanismError("No se encontró exactamente un contenedor con esa dirección")
        extra = set(_networks(matches[0])) - {self._corporate, self._quarantine}
        if extra:
            # Seguiría siendo accesible por esas redes: se rechaza sin modificarlo.
            raise MechanismError(
                "El equipo está conectado a otras redes y no quedaría aislado: "
                + ", ".join(sorted(extra))
            )
        return matches[0]["Id"]

    def isolate(self, target: str, ip: str) -> None:
        docker = self._docker()
        try:
            docker.disconnect_container_from_network(target, self._corporate)
            if self._quarantine not in self._attached(docker, target):
                docker.connect_container_to_network(target, self._quarantine)
            self._require_only(docker, target, self._quarantine)
        except Exception as error:
            self._restore(docker, target, self._quarantine, self._corporate, _address(ip))
            raise MechanismError("El aislamiento no pudo completarse de forma segura") from error

    def release(self, target: str, ip: str) -> None:
        docker = self._docker()
        networks = self._attached(docker, target)
        if networks is None:
            raise MechanismError("El contenedor aislado ya no existe")
        if networks.get(self._corporate, {}).get("IPAddress") == ip:
            if self._quarantine in networks:
                try:
                    docker.disconnect_container_from_network(target, self._quarantine)
                except Exception as error:
                    raise MechanismError("No se pudo sacar al equipo de la cuarentena") from error
            return
        # Un contenedor sin redes procede de un traslado interrumpido y se recupera. Si está
        # en otra red, su estado es ajeno a la contención y no se modifica.
        if networks and self._quarantine not in networks:
            raise MechanismError("El contenedor no está en cuarentena")
        try:
            if self._quarantine in networks:
                docker.disconnect_container_from_network(target, self._quarantine)
            docker.connect_container_to_network(target, self._corporate, **_address(ip))
            self._require_only(docker, target, self._corporate)
        except Exception as error:
            self._restore(docker, target, self._corporate, self._quarantine)
            raise MechanismError("La liberación no pudo completarse de forma segura") from error

    def is_isolated(self, target: str) -> bool:
        networks = self._attached(self._docker(), target)
        return networks is not None and self._corporate not in networks

    def _docker(self):
        try:
            return self._connect()
        except Exception as error:
            raise MechanismError("Docker no está disponible") from error

    @staticmethod
    def _attached(docker, target: str) -> dict | None:
        """Redes actuales del contenedor; None solo si Docker confirma que no existe."""
        try:
            found = docker.containers(all=True, filters={"id": target})
        except Exception as error:
            raise MechanismError("No se pudo consultar Docker") from error
        return _networks(found[0]) if found else None

    def _require_only(self, docker, target: str, network: str) -> None:
        attached = set(self._attached(docker, target) or ())
        if attached != {network}:
            raise MechanismError(f"Redes inesperadas: {sorted(attached)}; se esperaba {network}")

    def _restore(self, docker, target, leave: str, back_to: str, address=None) -> None:
        """Deshace un traslado incompleto sin ocultar el error que lo provocó.

        El fallo de un paso no impide intentar el siguiente. Los errores se registran, pero
        no se lanzan, porque el llamador ya propaga la causa original.
        """
        try:
            attached = set(self._attached(docker, target) or ())
        except MechanismError:
            log.exception("No se pudo leer la red de %s; se intenta restaurar", target)
            attached = {leave}
        if leave in attached:
            try:
                docker.disconnect_container_from_network(target, leave)
            except Exception:
                log.exception("No se pudo sacar a %s de %s", target, leave)
        if back_to not in attached:
            try:
                docker.connect_container_to_network(target, back_to, **(address or {}))
            except Exception:
                log.exception(
                    "El contenedor %s no pudo volver a %s: revisar su red a mano", target, back_to
                )


def _networks(container: dict) -> dict:
    return (container.get("NetworkSettings") or {}).get("Networks") or {}


def _address(ip: str) -> dict[str, str]:
    """Fija la dirección del inventario; sin ella, Docker asignaría otra."""
    return {"ipv6_address" if ":" in ip else "ipv4_address": ip}
