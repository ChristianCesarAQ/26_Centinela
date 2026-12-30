"""Mantiene la base de datos al día con el servicio de contención.

El servicio libera por su cuenta los equipos cuyo plazo vence. Este proceso refleja esos
cambios en el panel y resuelve las órdenes de las que no se obtuvo respuesta.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Action
from app.db.repository import InvalidAlertTransition

from .actions import apply_status, deliver, fail_action
from .client import (
    ContainmentError,
    ContainmentGateway,
    UnknownContainment,
    gateway_from_env,
)
from .orders import ORDER_VALIDITY

log = logging.getLogger("app.containment.monitor")

INTERVAL_S = 5


class UntrackedContainment(Exception):
    """Una contención activa no consta en el servicio, por ejemplo si se borró su volumen.

    No se da por liberada: el equipo podría seguir aislado sin que nadie lo controle.
    """


class MonitorError(RuntimeError):
    """Alguna acción no pudo actualizarse."""


class ContainmentMonitor:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        *,
        gateway: Callable[[], ContainmentGateway] = gateway_from_env,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = session_factory
        self._gateway = gateway
        self._clock = clock
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_problem: str | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="containment", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def run_once(self) -> None:
        with self._sessions() as session:
            with session.begin():
                actions = session.execute(
                    select(
                        Action.action_id,
                        Action.status,
                        Action.command_nonce,
                        Action.command_timestamp,
                        Action.signature,
                    ).where(
                        Action.status.in_(("pending", "executed")),
                        Action.command_nonce.is_not(None),
                    )
                ).all()
            if not actions:
                return
            gateway = self._gateway()
            problems = []
            for action in actions:
                # Una acción con problemas no impide actualizar el resto. Sin servicio, en
                # cambio, no hay nada que consultar.
                try:
                    self._update(session, action, gateway)
                except (UntrackedContainment, InvalidAlertTransition) as error:
                    problems.append(f"acción {action.action_id}: {error}")
        if problems:
            raise MonitorError("; ".join(problems))

    def _update(self, session: Session, action, gateway: ContainmentGateway) -> None:
        try:
            status = gateway.client.get(action.command_nonce)
        except UnknownContainment as error:
            if action.status == "executed":
                raise UntrackedContainment(
                    "el servicio no la reconoce; comprobar a mano la red de su equipo"
                ) from error
            self._resend(session, action, gateway)
            return
        with session.begin():
            apply_status(session, action.action_id, status)

    def _resend(self, session: Session, action, gateway: ContainmentGateway) -> None:
        """Repite una orden que no llegó, mientras siga vigente."""
        if self._clock() < action.command_timestamp + ORDER_VALIDITY:
            deliver(session, action.action_id, action.signature.decode("ascii"), gateway)
            return
        with session.begin():
            fail_action(session, action.action_id, "La orden no llegó al servicio de contención")

    def _run(self) -> None:
        while not self._stop.wait(INTERVAL_S):
            try:
                self.run_once()
                self._report(None)
            except (ContainmentError, MonitorError, ValueError, OSError) as error:
                self._report(str(error))
            except Exception:
                log.exception("Falló la actualización de las contenciones")

    def _report(self, problem: str | None) -> None:
        """Registra un problema una sola vez mientras se repite."""
        if problem and problem != self._last_problem:
            log.error("Contenciones sin actualizar: %s", problem)
        self._last_problem = problem
