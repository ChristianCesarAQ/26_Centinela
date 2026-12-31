"""Integridad de la auditoría.

PostgreSQL encadena cada registro con el anterior al confirmarlo. Este módulo recalcula la
cadena sin usar la base de datos y la contrasta con las huellas que conserva el servicio de
contención, que el backend puede ampliar pero no modificar:

    docker compose exec backend python -m app.audit
"""

from __future__ import annotations

import hashlib
import json
import logging
import sys
import threading
from collections.abc import Callable, Iterable, Mapping
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.containment.client import (
    ContainmentClient,
    ContainmentError,
    OrderRejected,
)
from app.db.database import get_engine
from app.db.models import AuditEvent

log = logging.getLogger("app.audit")

INTERVAL_S = 10
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class Link(NamedTuple):
    """Posición de un registro en la cadena y su huella."""

    position: int
    hash: str


GENESIS = Link(0, "0" * 64)


class AuditTampered(Exception):
    """La auditoría no coincide con su cadena o con las huellas del testigo."""


def next_link(previous: Link, event: AuditEvent) -> Link:
    position = previous.position + 1
    # Reproduce el formato de json_build_array, con el que calcula la huella el disparador.
    content = json.dumps(
        [
            position,
            event.audit_id,
            event.user_id,
            event.event_type,
            event.entity_type,
            event.entity_id,
            (event.occurred_at - _EPOCH) // timedelta(microseconds=1),
        ],
        ensure_ascii=False,
    )
    return Link(position, hashlib.sha256((previous.hash + content).encode()).hexdigest())


def verify(
    events: Iterable[AuditEvent],
    anchors: Mapping[int, str],
    start: Link = GENESIS,
) -> Link:
    """Comprueba los registros, ordenados por posición, y devuelve el último eslabón."""
    current = start
    for event in events:
        expected = next_link(current, event)
        if Link(event.chain_position, event.chain_hash) != expected:
            raise AuditTampered(
                f"El registro {event.audit_id} fue modificado, o falta alguno antes de él"
            )
        if anchors.get(expected.position, expected.hash) != expected.hash:
            raise AuditTampered(
                f"La cadena se rehízo: el registro {event.audit_id} no coincide con el testigo"
            )
        current = expected
    if anchors and max(anchors) > current.position:
        raise AuditTampered(
            f"Faltan registros: el testigo conoce {max(anchors)} y solo hay {current.position}"
        )
    return current


def verify_database(session: Session, anchors: Mapping[int, str]) -> Link:
    unsealed = session.scalar(
        select(func.count()).select_from(AuditEvent).where(AuditEvent.chain_position.is_(None))
    )
    if unsealed:
        raise AuditTampered(f"{unsealed} registros no pertenecen a la cadena")
    events = session.scalars(
        select(AuditEvent)
        .order_by(AuditEvent.chain_position)
        .execution_options(yield_per=1000, populate_existing=True)
    )
    with closing(events):
        return verify(events, anchors)


class AuditWitness:
    """Entrega periódicamente al servicio de contención la última huella de la cadena."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        client: Callable[[], ContainmentClient] = ContainmentClient.from_env,
    ) -> None:
        self._sessions = session_factory
        self._new_client = client
        self._client: ContainmentClient | None = None
        self._delivered: Link | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_problem: str | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="testigo", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def run_once(self) -> None:
        with self._sessions() as session:
            row = session.execute(
                select(AuditEvent.chain_position, AuditEvent.chain_hash)
                .where(AuditEvent.chain_position.is_not(None))
                .order_by(AuditEvent.chain_position.desc())
                .limit(1)
            ).first()
        head = Link(*row) if row else None
        if head is None or head == self._delivered:
            return
        self._client = self._client or self._new_client()
        self._client.anchor(head.position, head.hash)
        self._delivered = head

    def _run(self) -> None:
        while not self._stop.wait(INTERVAL_S):
            problem = None
            try:
                self.run_once()
            except OrderRejected as error:
                problem = f"Posible alteración de la auditoría: {error}"
            except (ContainmentError, SQLAlchemyError, ValueError) as error:
                problem = f"No se pudo entregar la huella de la auditoría: {error}"
            except Exception:
                log.exception("Falló la entrega de la huella de la auditoría")
            # Un problema que se repite se registra una sola vez.
            if problem and problem != self._last_problem:
                log.error(problem)
            self._last_problem = problem


def main() -> int:
    """Devuelve 0 si la auditoría está íntegra, 1 si se alteró y 2 si no pudo comprobarse."""
    try:
        anchors = ContainmentClient.from_env().anchors()
        with Session(get_engine()) as session:
            last = verify_database(session, anchors)
    except AuditTampered as error:
        print(f"ALTERADA. {error}", file=sys.stderr)
        return 1
    except (ContainmentError, SQLAlchemyError, ValueError) as error:
        print(f"No se pudo comprobar: {error}", file=sys.stderr)
        return 2
    print(f"Íntegra: {last.position} registros, contrastados con {len(anchors)} huellas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
