"""Configuración del servicio, leída del entorno y validada al arrancar."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from pydantic import BeforeValidator, StringConstraints
from pydantic_settings import BaseSettings, SettingsConfigDict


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
