"""Evaluación determinista de propuestas de contención

Este módulo todavia no llama a Docker, MCP, LangGraph ni al LLM. Devuelve una
decisión que un componente de actuación podrá ejecutar luego
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from threading import Lock

from .models import (
    ActionProposal,
    Decision,
    DecisionType,
    PolicyConfig,
    PolicyDecision,
)


class PolicyEngine:
    """Aplica las reglas de contención sin efectos secundarios."""

    def __init__(
        self,
        config: PolicyConfig | None = None,
        autonomous_action_times: Iterable[datetime] = (),
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.config = config or PolicyConfig()
        self._validate_config()
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._autonomous_action_times = list(autonomous_action_times)
        self._lock = Lock()

    def evaluate(self, proposal: ActionProposal) -> PolicyDecision:
        with self._lock:
            now = self._aware(self._clock())
            recent_actions = self._recent_autonomous_actions(now)
            rejected = self._validate(proposal)
            if rejected is not None:
                return self._result(
                    rejected,
                    proposal,
                    now,
                    len(recent_actions),
                )

            ttl = proposal.ttl_min or self.config.default_ttl_min
            if proposal.host_id.casefold() in {
                host.casefold() for host in self.config.protected_hosts
            }:
                return self._result(
                    "El host pertenece a la lista protegida y nunca puede aislarse",
                    proposal,
                    now,
                    len(recent_actions),
                )

            if (
                proposal.anomaly_score >= self.config.high_score_min
                and proposal.confidence >= self.config.high_confidence_min
            ):
                if len(recent_actions) >= self.config.autonomous_action_limit:
                    return self._result(
                        "Se alcanzó el límite de aislamientos autónomos por hora",
                        proposal,
                        now,
                        len(recent_actions),
                        DecisionType.APPROVAL_REQUIRED,
                        ttl,
                    )
                return self._result(
                    "Score y confianza altos; aislamiento autónomo permitido",
                    proposal,
                    now,
                    len(recent_actions),
                    DecisionType.AUTONOMOUS,
                    ttl,
                )

            if (
                proposal.anomaly_score >= self.config.medium_score_min
                and proposal.confidence >= self.config.medium_confidence_min
            ):
                return self._result(
                    "Confianza media; requiere aprobación de un administrador",
                    proposal,
                    now,
                    len(recent_actions),
                    DecisionType.APPROVAL_REQUIRED,
                    ttl,
                )

            return self._result(
                "Confianza baja; solo se registra el evento",
                proposal,
                now,
                len(recent_actions),
                DecisionType.LOG_ONLY,
                ttl,
            )

    def record_autonomous_action(self, occurred_at: datetime | None = None) -> None:
        """Registra una acción después de que la capa de actuación la ejecuta."""
        with self._lock:
            timestamp = self._aware(occurred_at or self._clock())
            self._autonomous_action_times.append(timestamp)

    def _validate_config(self) -> None:
        if self.config.autonomous_action_limit < 0:
            raise ValueError("autonomous_action_limit no puede ser negativo")
        if self.config.action_window_hours <= 0:
            raise ValueError("action_window_hours debe ser mayor que cero")
        if self.config.default_ttl_min < 1:
            raise ValueError("default_ttl_min debe ser mayor que cero")
        if self.config.max_ttl_min < self.config.default_ttl_min:
            raise ValueError(
                "max_ttl_min no puede ser menor que default_ttl_min")
        thresholds = (
            self.config.medium_confidence_min,
            self.config.high_confidence_min,
            self.config.medium_score_min,
            self.config.high_score_min,
        )
        if any(not 0 <= threshold <= 1 for threshold in thresholds):
            raise ValueError("Los umbrales deben estar entre 0 y 1")
        if self.config.medium_confidence_min > self.config.high_confidence_min:
            raise ValueError(
                "El umbral medio de confianza no puede superar al alto")
        if self.config.medium_score_min > self.config.high_score_min:
            raise ValueError(
                "El umbral medio de score no puede superar al alto")

    def _validate(self, proposal: ActionProposal) -> str | None:
        if proposal.action != "quarantine_host":
            return "La acción no está permitida por el motor de políticas"
        if not proposal.host_id.strip():
            return "El host objetivo es obligatorio"
        if not proposal.host_exists:
            return "El host objetivo no existe"
        if not 0 <= proposal.anomaly_score <= 1:
            return "El score de anomalía debe estar entre 0 y 1"
        if not 0 <= proposal.confidence <= 1:
            return "La confianza debe estar entre 0 y 1"
        if not proposal.reversible:
            return "La acción debe ser reversible"
        if proposal.ttl_min is not None and (
            proposal.ttl_min < 1 or proposal.ttl_min > self.config.max_ttl_min
        ):
            return f"El TTL debe estar entre 1 y {self.config.max_ttl_min} minutos"
        return None

    def _recent_autonomous_actions(self, now: datetime) -> list[datetime]:
        cutoff = now - timedelta(hours=self.config.action_window_hours)
        self._autonomous_action_times = [
            timestamp
            for timestamp in self._autonomous_action_times
            if cutoff <= self._aware(timestamp) <= now
        ]
        return self._autonomous_action_times

    @staticmethod
    def _aware(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @staticmethod
    def _result(
        reason: str,
        proposal: ActionProposal,
        evaluated_at: datetime,
        autonomous_count: int,
        decision_type: DecisionType = DecisionType.REJECTED,
        ttl: int | None = None,
    ) -> PolicyDecision:
        return PolicyDecision(
            decision=Decision(
                type=decision_type,
                reason=reason,
                action=proposal.action,
                host_id=proposal.host_id,
                ttl_min=ttl,
            ),
            evaluated_at=evaluated_at,
            autonomous_actions_in_window=autonomous_count,
        )
