"""Registro propio de contenciones, en SQLite.

No se comparte con el backend. Así, quien controle el backend o PostgreSQL no puede
alterar qué está aislado ni cuándo vence, y la liberación no depende de ninguno de los dos.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, fields, replace
from datetime import datetime
from enum import StrEnum
from pathlib import Path


class State(StrEnum):
    APPLYING = "applying"  # registrada antes de modificar la red
    ISOLATED = "isolated"
    FAILED = "failed"
    RELEASED = "released"  # por una orden
    EXPIRED = "expired"  # al vencer el plazo
    LOST = "lost"  # el equipo volvió a la red sin intervención del servicio


@dataclass(frozen=True)
class Containment:
    id: str
    ip: str
    ttl_min: int
    simulated: bool
    state: State
    requested_at: datetime
    kind: str = "isolate"  # o "block", si es un bloqueo en el firewall
    # Contenedor aislado o, en un bloqueo, la propia dirección.
    container_id: str | None = None
    isolated_at: datetime | None = None
    expires_at: datetime | None = None  # None: hasta que se ordene la liberación
    closed_at: datetime | None = None
    error: str | None = None

    def update(self, **changes) -> Containment:
        return replace(self, **changes)


_COLUMNS = tuple(field.name for field in fields(Containment))
_DATES = ("requested_at", "isolated_at", "expires_at", "closed_at")


class Registry:
    """Acceso al registro. No es seguro entre hilos: lo serializa ``ContainmentService``."""

    def __init__(self, path: Path | str) -> None:
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._db:
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS containments (
                    id TEXT PRIMARY KEY, ip TEXT NOT NULL, ttl_min INTEGER NOT NULL,
                    simulated INTEGER NOT NULL, state TEXT NOT NULL, requested_at TEXT NOT NULL,
                    container_id TEXT, isolated_at TEXT, expires_at TEXT, closed_at TEXT, error TEXT
                )"""
            )
            columns = {row["name"] for row in self._db.execute("PRAGMA table_info(containments)")}
            if "kind" not in columns:  # registro creado antes de que existieran los bloqueos
                self._db.execute(
                    "ALTER TABLE containments ADD COLUMN kind TEXT NOT NULL DEFAULT 'isolate'"
                )

    def get(self, containment_id: str) -> Containment | None:
        row = self._db.execute(
            "SELECT * FROM containments WHERE id = ?", (containment_id,)
        ).fetchone()
        return _from_row(row) if row else None

    def active(self) -> list[Containment]:
        """Contenciones en curso o cuya aplicación quedó interrumpida."""
        rows = self._db.execute(
            "SELECT * FROM containments WHERE state IN (?, ?) ORDER BY requested_at",
            (State.APPLYING, State.ISOLATED),
        ).fetchall()
        return [_from_row(row) for row in rows]

    def save(self, containment: Containment) -> Containment:
        values = [_to_column(getattr(containment, name)) for name in _COLUMNS]
        with self._db:
            self._db.execute(
                f"INSERT OR REPLACE INTO containments ({', '.join(_COLUMNS)}) "
                f"VALUES ({', '.join('?' * len(_COLUMNS))})",
                values,
            )
        return containment

    def close(self) -> None:
        self._db.close()


def _to_column(value):
    return value.isoformat() if isinstance(value, datetime) else value


def _from_row(row: sqlite3.Row) -> Containment:
    values = dict(row)
    for name in _DATES:
        if values[name] is not None:
            values[name] = datetime.fromisoformat(values[name])
    values["simulated"] = bool(values["simulated"])
    values["state"] = State(values["state"])
    return Containment(**values)
