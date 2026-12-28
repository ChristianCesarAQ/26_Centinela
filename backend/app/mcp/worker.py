"""Proceso independiente que mantiene al día las contenciones.

Libera las que tienen el TTL vencido y cierra las que ya no están vigentes en la red.

Se ejecuta fuera de la API para que la reversión no dependa de su disponibilidad:
un aislamiento temporal debe terminar aunque el backend esté detenido.
"""

from __future__ import annotations

import logging
import time

from sqlalchemy.orm import Session

from app.config import ContainmentSettings
from app.db.database import get_engine

from .actions import close_lost_containments, release_expired_actions
from .execution import quarantine_executor_from_env

log = logging.getLogger("app.mcp.worker")


def run_once() -> int:
    """Ejecuta un ciclo y devuelve cuántas contenciones liberó por TTL."""
    executor = quarantine_executor_from_env()
    with Session(get_engine()) as session:
        with session.begin():
            lost = close_lost_containments(session, executor)
        if lost:
            log.warning("Contenciones que ya no estaban vigentes en la red: %s", lost)
        with session.begin():
            return release_expired_actions(session, executor)


def main() -> None:
    # Se lee fuera del ciclo para que una configuración no válida impida el arranque.
    interval = ContainmentSettings().ttl_check_interval_s
    while True:
        try:
            released = run_once()
            if released:
                log.info("Contenciones revertidas por TTL: %s", released)
        except Exception:
            # Un ciclo fallido no debe detener el proceso: las contenciones pendientes
            # siguen vencidas y se procesan en el siguiente.
            log.exception("Falló el ciclo de reversión TTL")
        time.sleep(interval)


if __name__ == "__main__":
    main()
