"""Testigo de la auditoría del backend.

El backend encadena sus registros de auditoría, pero quien lo controle podría rehacer la
cadena completa. Este servicio guarda la huella del último registro a medida que avanza y no
ofrece ninguna forma de cambiar las anteriores: lo escrito antes de una intrusión ya no puede
alterarse sin que se note.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class Anchor(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    position: int = Field(gt=0, lt=2**63)
    hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class AnchorConflict(Exception):
    """La huella contradice lo ya registrado: la cadena retrocede o cambió."""


class Witness:
    def __init__(self, path: Path | str) -> None:
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._db:
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS audit_anchors (
                    position INTEGER PRIMARY KEY, hash TEXT NOT NULL, received_at TEXT NOT NULL
                )"""
            )

    def record(self, anchor: Anchor) -> None:
        """Añade una huella posterior a todas las anteriores. Repetir la última no tiene efecto."""
        with self._lock, self._db:
            last = self._db.execute(
                "SELECT position, hash FROM audit_anchors ORDER BY position DESC LIMIT 1"
            ).fetchone()
            if last == (anchor.position, anchor.hash):
                return
            if last is not None and anchor.position <= last[0]:
                raise AnchorConflict("La auditoría contradice una huella ya registrada")
            self._db.execute(
                "INSERT INTO audit_anchors VALUES (?, ?, ?)",
                (anchor.position, anchor.hash, datetime.now(UTC).isoformat()),
            )

    def anchors(self) -> list[Anchor]:
        with self._lock:
            rows = self._db.execute(
                "SELECT position, hash FROM audit_anchors ORDER BY position"
            ).fetchall()
        return [Anchor(position=position, hash=digest) for position, digest in rows]

    def close(self) -> None:
        self._db.close()
