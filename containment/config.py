"""Configuración del servicio, leída del entorno y validada al arrancar."""

from __future__ import annotations

from ipaddress import IPv4Network, IPv6Network, ip_network
from pathlib import Path
from typing import Annotated

from pydantic import BeforeValidator, Field, StringConstraints, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _strict_flag(value: object) -> bool:
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().casefold()
    if normalized not in ("true", "false"):
        raise ValueError("debe ser exactamente true o false")
    return normalized == "true"


# Pydantic también admite "yes" u "off". Se rechazan: una errata nunca debe decidir si se
# modifica la red.
Flag = Annotated[bool, BeforeValidator(_strict_flag)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Settings(BaseSettings):
    # Compose transmite como cadena vacía las variables sin valor de .env.
    model_config = SettingsConfigDict(
        env_prefix="CONTAINMENT_", env_ignore_empty=True, frozen=True, hide_input_in_errors=True
    )

    dry_run: Flag = True
    corporate_network: Text = "vlan-corp"
    quarantine_network: Text = "vlan-quarantine"
    docker_url: Text = "tcp://docker-proxy:2375"
    public_key_path: Path = Path("/run/secrets/containment-public-key.pem")
    inventory_path: Path = Path("/app/inventory.json")
    registry_path: Path = Path("/data/containments.db")
    firewall_socket: Path = Path("/run/firewall/control.sock")
    # La misma variable y los mismos valores por defecto que el backend (RFC 1918 y RFC 4193).
    # NoDecode: la lista se expresa separada por comas, no en JSON.
    internal_networks: Annotated[tuple[IPv4Network | IPv6Network, ...], NoDecode] = Field(
        default=tuple(
            ip_network(value)
            for value in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
        ),
        validation_alias="INTERNAL_NETWORKS",
    )

    @field_validator("internal_networks", mode="before")
    @classmethod
    def _split_networks(cls, value: object) -> object:
        if isinstance(value, str):
            return tuple(item.strip() for item in value.split(",") if item.strip())
        return value
