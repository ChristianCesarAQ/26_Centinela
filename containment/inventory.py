"""Límites sobre qué puede aislarse o bloquearse.

El servicio lee su propia copia del inventario: la lista de equipos protegidos no depende de
lo que afirme el emisor de la orden ni del contenido de la base de datos.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class _Host(BaseModel):
    # Se rechazan los campos desconocidos: una errata en "protected" dejaría sin
    # protección al equipo.
    model_config = ConfigDict(extra="forbid", strict=True)

    ip: str
    hostname: str
    protected: bool = False


class _Inventory(BaseModel):
    hosts: list[_Host]


@dataclass(frozen=True)
class Limits:
    registered: frozenset[IPv4Address | IPv6Address]
    protected: frozenset[IPv4Address | IPv6Address]
    internal: tuple[IPv4Network | IPv6Network, ...]

    def can_isolate(self, ip: str) -> bool:
        address = ip_address(ip)
        return address in self.registered and address not in self.protected

    def can_block(self, ip: str) -> bool:
        """Solo direcciones externas: un bloqueo nunca debe cortar la propia red."""
        address = ip_address(ip)
        return not (
            address in self.registered
            or any(address in network for network in self.internal)
            or address.is_loopback
            or address.is_link_local
            or address.is_multicast
            or address.is_unspecified
        )


def load_limits(path: Path, internal: Iterable[IPv4Network | IPv6Network]) -> Limits:
    """Un inventario no válido impide el arranque."""
    hosts = _Inventory.model_validate_json(path.read_text(encoding="utf-8")).hosts
    return Limits(
        registered=frozenset(ip_address(host.ip) for host in hosts),
        protected=frozenset(ip_address(host.ip) for host in hosts if host.protected),
        internal=tuple(internal),
    )
