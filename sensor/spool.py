"""Almacén en disco de las alertas pendientes de entrega.

Cada alerta ocupa un archivo, que se elimina cuando el backend confirma su recepción. Las
pendientes sobreviven así a una caída del backend o a un reinicio del sensor.
"""

import os
import time
from pathlib import Path


class SpoolFull(Exception):
    """Se alcanzó el máximo de alertas pendientes."""


class Spool:
    def __init__(self, directory, max_pending):
        self._directory = Path(directory)
        self._directory.mkdir(parents=True, exist_ok=True)
        self._max_pending = max_pending

    def add(self, alert_id, body):
        if len(self.pending()) >= self._max_pending:
            raise SpoolFull
        # El nombre comienza por el instante de creación para conservar el orden de entrega.
        path = self._directory / f"{time.time_ns():020d}-{alert_id}.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(body)
        # El cambio de nombre es atómico: nunca se lee una alerta escrita a medias.
        os.replace(temporary, path)

    def pending(self):
        """Archivos pendientes, del más antiguo al más reciente."""
        return sorted(self._directory.glob("*.json"))

    @staticmethod
    def remove(path):
        path.unlink(missing_ok=True)
