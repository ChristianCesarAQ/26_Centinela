"""Equipos que pueden aislarse, según el inventario.

El servicio lee su propia copia: la lista de equipos protegidos no depende de lo que
afirme el emisor de la orden ni del contenido de la base de datos.
"""

from __future__ import annotations

from ipaddress import ip_address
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


def load_isolatable(path: Path) -> frozenset[str]:
    """Direcciones registradas y no protegidas. Un inventario no válido impide el arranque."""
    hosts = _Inventory.model_validate_json(path.read_text(encoding="utf-8")).hosts
    protected = {ip_address(host.ip) for host in hosts if host.protected}
    return frozenset(str(ip) for host in hosts if (ip := ip_address(host.ip)) not in protected)
