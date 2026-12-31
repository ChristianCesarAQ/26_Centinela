"""Adaptador del motor de políticas con el límite horario respaldado por PostgreSQL."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Host
from app.db.repository import is_blocked, is_contained, recent_autonomous_decision_times
from app.policy import (
    ActionProposal,
    ContainmentAction,
    PolicyConfig,
    PolicyDecision,
    PolicyEngine,
)

from ..ports import utc_now

# Identificador arbitrario del bloqueo consultivo; debe ser único en la base de datos.
_AUTONOMOUS_LIMIT_LOCK = 7_301_001


class PostgreSQLPolicyEvaluator:
    """Aplica el límite horario a partir de las decisiones autónomas persistidas.

    Una decisión consume cupo desde que se registra, aunque su contención falle. El
    bloqueo consultivo se mantiene hasta el final de la transacción e impide que dos
    alertas simultáneas ocupen la misma plaza. Se adquiere después de consultar al
    modelo para que los análisis puedan ejecutarse en paralelo.
    """

    def __init__(
        self,
        session: Session,
        config: PolicyConfig | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._session = session
        self.config = config or PolicyConfig()
        self._clock = clock

    def evaluate(self, proposal: ActionProposal) -> PolicyDecision:
        self._session.execute(select(func.pg_advisory_xact_lock(_AUTONOMOUS_LIMIT_LOCK)))
        since = self._clock() - timedelta(hours=self.config.action_window_hours)
        recent = recent_autonomous_decision_times(self._session, since)
        host_id = self._session.scalar(
            select(Host.host_id).where(Host.hostname == proposal.host_id)
        )
        contained = (
            is_blocked(self._session, proposal.host_id)
            if proposal.action == ContainmentAction.BLOCK_IP
            else host_id is not None and is_contained(self._session, host_id)
        )
        if contained:
            proposal = replace(proposal, already_contained=True)
        return PolicyEngine(self.config, recent, self._clock).evaluate(proposal)
