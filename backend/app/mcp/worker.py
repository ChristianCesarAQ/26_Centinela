"""Reconciliador de TTL para liberar contenciones 
    expiradas"""

from __future__ import annotations

import logging
import os
import time

from sqlalchemy.orm import Session

from app.db.database import get_engine

from .actions import release_expired_actions
from .execution import quarantine_executor_from_env

log = logging.getLogger("app.mcp.worker")


def run_once() -> int:
    docker_client = None
    if os.environ.get("MCP_DRY_RUN", "true").strip().casefold() != "true":
        import docker

        docker_client = docker.from_env()
    releaser = quarantine_executor_from_env(docker_client)
    with Session(get_engine()) as session:
        with session.begin():
            return release_expired_actions(session, releaser)


def main() -> None:
    interval = int(os.environ.get("MCP_TTL_CHECK_INTERVAL_S", "30"))
    if interval < 1:
        raise ValueError("MCP_TTL_CHECK_INTERVAL_S debe ser positivo")
    while True:
        try:
            released = run_once()
            if released:
                log.info("Contenciones revertidas por TTL: %s", released)
        except Exception:
            log.exception("Falló el ciclo de reversión TTL")
        time.sleep(interval)


if __name__ == "__main__":
    main()
