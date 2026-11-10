"""Adaptador del Policy Engine con el límite horario persistido"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.repository import recent_autonomous_decision_times
from app.policy import ActionProposal, PolicyConfig, PolicyDecision, PolicyEngine

from ..ports import utc_now

_AUTONOMOUS_LIMIT_LOCK = 7_301_001  # clave de pg_advisory_xact_lock


class PostgreSQLPolicyEvaluator:
    """Calcula el límite horario con las decisiones autónomas ya guardadas

    Cada decisión autónoma cuenta desde que se registra, aunque todavía no se
    haya ejecutado. El bloqueo dura hasta el commit del resultado, así dos
    alertas simultáneas no pueden ocupar el mismo cupo; se toma aquí, después
    de la llamada al modelo, para no serializar los análisis.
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
        return PolicyEngine(self.config, recent, self._clock).evaluate(proposal)
