"""Adaptadores del inventario de hosts, en memoria y sobre PostgreSQL."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from ipaddress import ip_address

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.alerts import classify_host
from app.config import NetworkSettings
from app.db.models import Host

from ..models import HostInfo


class StaticHostInventory:
    """Inventario en memoria, útil para pruebas y demostraciones.

    Los hosts protegidos deben figurar con el nombre que emplea la política;
    de lo contrario, su lista de protección no los reconocería.
    """

    def __init__(
        self,
        hosts: Mapping[str, str],
        protected_hosts: Iterable[str] = (),
    ) -> None:
        self._internal_networks = NetworkSettings().internal_networks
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
            kind=classify_host(
                normalized_ip,
                registered=name is not None,
                protected=normalized_ip in self._protected,
                internal_networks=self._internal_networks,
            ),
        )


class PostgreSQLHostInventory:
    """Resuelve hosts registrados mediante la sesión que recibe."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._internal_networks = NetworkSettings().internal_networks

    def resolve(self, ip: str) -> HostInfo:
        normalized_ip = str(ip_address(ip))
        host = self._session.scalar(select(Host).where(Host.ip_address == normalized_ip))
        # save_alert inserta cualquier IP que observa, por lo que figurar en la tabla no
        # acredita al host. Solo el inventario puede marcarlo como registrado.
        registered = host is not None and host.is_registered
        return HostInfo(
            ip=normalized_ip,
            host_id=host.host_id if registered else None,
            name=host.hostname if registered else None,
            kind=classify_host(
                normalized_ip,
                registered=registered,
                protected=registered and host.is_protected,
                internal_networks=self._internal_networks,
            ),
        )


class PerCallHostInventory:
    """Abre una sesión por consulta y la cierra antes de invocar al modelo.

    Evita retener una conexión de base de datos durante la llamada externa.
    """

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def resolve(self, ip: str) -> HostInfo:
        with self._session_factory() as session:
            return PostgreSQLHostInventory(session).resolve(ip)
