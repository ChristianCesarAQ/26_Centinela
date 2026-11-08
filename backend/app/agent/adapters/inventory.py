"""Adaptadores de inventario estático y persistido de hosts."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from ipaddress import ip_address
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import HostInfo
from app.db.models import Host


class StaticHostInventory:
    """Traduce la IP de la alerta al nombre que usa el Policy Engine

    Una IP que no está en el inventario se informa como inexistente, así que el
    Policy Engine rechaza la propuesta. Los hosts protegidos (gateway, dns,
    backend, sensor) deben figurar con su IP para que la lista protegida aplique.
    """

    def __init__(
        self,
        hosts: Mapping[str, str],
        protected_hosts: Iterable[str] = (),
    ) -> None:
        self._hosts: dict[str, str] = {}
        self._protected = {str(ip_address(ip)) for ip in protected_hosts}
        for ip, name in hosts.items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"El host {ip} necesita un nombre no vacío")
            self._hosts[str(ip_address(ip))] = name.strip()

    def resolve(self, ip: str) -> HostInfo:
        name = self._hosts.get(str(ip_address(ip)))
        normalized_ip = str(ip_address(ip))
        return HostInfo(
            ip=normalized_ip,
            name=name,
            exists=name is not None,
            is_protected=normalized_ip in self._protected,
        )


class PostgreSQLHostInventory:
    """Resuelve hosts desde la tabla hosts con la sesión recibida."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def resolve(self, ip: str) -> HostInfo:
        normalized_ip = str(ip_address(ip))
        host = self._session.scalar(
            select(Host).where(Host.ip_address == normalized_ip)
        )
        # save_alert crea el host al verlo: estar en la tabla no prueba que exista.
        if host is None or not host.is_registered:
            return HostInfo(ip=normalized_ip, exists=False)
        return HostInfo(
            ip=normalized_ip,
            host_id=host.host_id,
            name=host.hostname,
            exists=True,
            is_protected=host.is_protected,
        )


class PerCallHostInventory:
    """Abre una sesión por consulta para no retener una conexión durante el modelo."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def resolve(self, ip: str) -> HostInfo:
        with self._session_factory() as session:
            return PostgreSQLHostInventory(session).resolve(ip)
