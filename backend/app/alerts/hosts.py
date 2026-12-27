"""Clasificación de los equipos que intervienen en una alerta."""

from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum
from ipaddress import IPv4Network, IPv6Network, ip_address


class HostKind(StrEnum):
    """Relación de un equipo con la red vigilada; determina si puede aislarse."""

    REGISTERED = "registered"
    PROTECTED = "protected"  # registrado, pero su aislamiento interrumpiría la red
    UNREGISTERED = "unregistered"  # interno y ausente del inventario
    EXTERNAL = "external"


class AlertPriority(StrEnum):
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


def classify_host(
    ip: str,
    *,
    registered: bool,
    protected: bool,
    internal_networks: Iterable[IPv4Network | IPv6Network],
) -> HostKind:
    if registered:
        return HostKind.PROTECTED if protected else HostKind.REGISTERED
    address = ip_address(ip)
    internal = any(address in network for network in internal_networks)
    return HostKind.UNREGISTERED if internal else HostKind.EXTERNAL


def alert_priority(origin: HostKind, target: HostKind) -> AlertPriority:
    """Ordena la atención humana según lo que está en juego, no según el score.

    Un equipo protegido que ataca puede estar comprometido y no admite una contención
    automática, por lo que nada mitiga el incidente hasta que interviene una persona.
    """
    if origin is HostKind.PROTECTED:
        return AlertPriority.CRITICAL
    if origin is HostKind.UNREGISTERED or target is HostKind.PROTECTED:
        return AlertPriority.HIGH
    return AlertPriority.NORMAL
