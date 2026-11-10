"""Carga el inventario confiable de hosts y sensores desde un archivo

entrypoint.sh lo ejecuta después de las migraciones. El archivo es la fuente de
verdad: un host o sensor que deja de figurar en él pierde su registro. Si el
archivo es inválido el backend no arranca.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from ipaddress import ip_address
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from .database import get_engine
from .models import Host, Sensor

DEFAULT_INVENTORY_FILE = Path(__file__).resolve().parents[2] / "inventory.json"


class HostEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    ip: str
    hostname: str = Field(min_length=1, max_length=255)
    protected: bool = False

    @field_validator("ip")
    @classmethod
    def normalize_ip(cls, value: str) -> str:
        return str(ip_address(value))


class SensorEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    name: str = Field(min_length=1, max_length=64)
    interface: str | None = Field(default=None, max_length=64)


class Inventory(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    hosts: tuple[HostEntry, ...]
    sensors: tuple[SensorEntry, ...]

    @model_validator(mode="after")
    def values_must_be_unique(self) -> Inventory:
        for label, values in (
            ("IP", [host.ip for host in self.hosts]),
            ("hostname", [host.hostname for host in self.hosts]),
            ("sensor", [sensor.name for sensor in self.sensors]),
        ):
            if len(values) != len(set(values)):
                raise ValueError(f"El inventario repite un valor de {label}")
        return self


def load_inventory(path: Path) -> Inventory:
    return Inventory.model_validate_json(path.read_text(encoding="utf-8"))


def apply_inventory(session: Session, inventory: Inventory, now: datetime) -> None:
    """Deja hosts y sensores como indica el archivo. No hace commit."""
    # Primero se limpia todo para que intercambiar nombres entre IPs no choque
    # con el UNIQUE de hostname.
    session.execute(
        update(Host)
        .where(Host.is_registered.is_(True))
        .values(is_registered=False, is_protected=False, hostname=None)
    )
    for entry in inventory.hosts:
        stmt = pg_insert(Host).values(
            ip_address=entry.ip,
            hostname=entry.hostname,
            is_protected=entry.protected,
            is_registered=True,
            first_seen=now,
            last_seen=now,
        )
        session.execute(stmt.on_conflict_do_update(
            index_elements=["ip_address"],
            set_={
                "hostname": stmt.excluded.hostname,
                "is_protected": stmt.excluded.is_protected,
                "is_registered": True,
            },
        ))

    session.execute(update(Sensor).values(is_active=False))
    for entry in inventory.sensors:
        stmt = pg_insert(Sensor).values(
            name=entry.name, interface=entry.interface, is_active=True)
        session.execute(stmt.on_conflict_do_update(
            index_elements=["name"],
            set_={"interface": stmt.excluded.interface, "is_active": True},
        ))
    session.flush()


def main() -> None:
    path = Path(os.environ.get("INVENTORY_FILE", DEFAULT_INVENTORY_FILE))
    inventory = load_inventory(path)
    with Session(get_engine()) as session, session.begin():
        apply_inventory(session, inventory, datetime.now(timezone.utc))
    print(f"Inventario cargado: {len(inventory.hosts)} hosts, {len(inventory.sensors)} sensores")


if __name__ == "__main__":
    main()
