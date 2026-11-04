"""Inventario de hosts provisional, hasta que exista la tabla en PostgreSQL"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from ipaddress import ip_address

from ..models import HostInfo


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
