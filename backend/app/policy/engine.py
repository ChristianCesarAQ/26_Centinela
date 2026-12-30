"""Evaluación determinista de las propuestas de contención.

El motor es la autoridad que decide; el modelo de lenguaje solo propone. No accede a
la red, a la base de datos ni a Docker: ante la misma propuesta, configuración, hora
e historial produce la misma decisión, lo que la hace reproducible y auditable.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from math import isfinite
from numbers import Real
from threading import Lock

from app.alerts import HostKind

from .models import (
    ActionProposal,
    ContainmentAction,
    Decision,
    DecisionType,
    PolicyConfig,
    PolicyDecision,
)

ESCALATION_REASONS = {
    HostKind.PROTECTED: (
        "El origen es un equipo protegido y nunca se aísla; podría estar comprometido y "
        "requiere intervención inmediata"
    ),
    HostKind.UNREGISTERED: (
        "El origen es un equipo interno que no figura en el inventario; es necesario identificarlo"
    ),
}


class PolicyEngine:
    """Traduce una propuesta en una decisión según reglas fijas.

    ``autonomous_action_times`` aporta el historial con el que se aplica el límite
    horario; quien construye el motor es responsable de obtenerlo de una fuente fiable.
    """

    def __init__(
        self,
        config: PolicyConfig | None = None,
        autonomous_action_times: Iterable[datetime] = (),
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.config = config or PolicyConfig()
        self._validate_config()
        self._clock = clock or (lambda: datetime.now(UTC))
        self._autonomous_action_times = list(autonomous_action_times)
        self._lock = Lock()

    def evaluate(self, proposal: ActionProposal) -> PolicyDecision:
        """Evalúa la propuesta; el orden de las reglas define su precedencia.

        1. Una propuesta inválida se rechaza.
        2. Un origen que no puede contenerse (protegido o ajeno al inventario) se escala a
           una persona. El modelo no puede evitarlo si el origen está protegido.
        3. Un origen ya contenido solo se registra. Bloquear uno externo siempre exige
           aprobación: su dirección puede estar falsificada y pertenecer a un tercero.
        4. Sin valoración del modelo se exige aprobación humana, si el score es suficiente.
        5. Score y confianza altos permiten el aislamiento autónomo, salvo que la evidencia
           sea antigua, abarque pocos puertos o se haya agotado el límite horario; en esos
           casos se exige aprobación.
        6. Score y confianza medios requieren aprobación.
        7. Cualquier otra combinación solo se registra.
        """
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
            kind = self._effective_kind(proposal)
            if kind in ESCALATION_REASONS:
                relevant = self._deserves_attention(proposal, kind)
                return self._result(
                    ESCALATION_REASONS[kind]
                    if relevant
                    else "Confianza o score bajos; solo se registra el evento",
                    proposal,
                    now,
                    len(recent_actions),
                    DecisionType.ESCALATED if relevant else DecisionType.LOG_ONLY,
                )
            if proposal.already_contained:
                return self._result(
                    "El origen ya está contenido; solo se registra el evento",
                    proposal,
                    now,
                    len(recent_actions),
                    DecisionType.LOG_ONLY,
                )
            if kind is HostKind.EXTERNAL:
                relevant = self._deserves_attention(proposal, kind)
                return self._result(
                    "El origen es externo; bloquearlo en el firewall requiere aprobación porque "
                    "su dirección puede estar falsificada"
                    if relevant
                    else "Confianza o score bajos; solo se registra el evento",
                    proposal,
                    now,
                    len(recent_actions),
                    DecisionType.APPROVAL_REQUIRED if relevant else DecisionType.LOG_ONLY,
                    ttl if relevant else None,
                )

            if proposal.confidence is None:
                relevant = proposal.anomaly_score >= self.config.medium_score_min
                return self._result(
                    "Sin valoración del modelo; requiere aprobación de un administrador"
                    if relevant
                    else "Score bajo y sin valoración del modelo; solo se registra el evento",
                    proposal,
                    now,
                    len(recent_actions),
                    DecisionType.APPROVAL_REQUIRED if relevant else DecisionType.LOG_ONLY,
                    ttl,
                )

            if (
                proposal.anomaly_score >= self.config.high_score_min
                and proposal.confidence >= self.config.high_confidence_min
            ):
                if proposal.dst_ports_distinct < self.config.autonomous_ports_min:
                    return self._result(
                        "Pocos puertos distintos: podría ser administración o monitorización; "
                        "requiere aprobación de un administrador",
                        proposal,
                        now,
                        len(recent_actions),
                        DecisionType.APPROVAL_REQUIRED,
                        ttl,
                    )
                max_age = timedelta(minutes=self.config.max_autonomous_age_min)
                if now - self._aware(proposal.observed_at) > max_age:
                    return self._result(
                        "La evidencia no es reciente; requiere aprobación de un administrador",
                        proposal,
                        now,
                        len(recent_actions),
                        DecisionType.APPROVAL_REQUIRED,
                        ttl,
                    )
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
        """Contabiliza una acción autónoma ya ejecutada para el límite horario."""
        with self._lock:
            timestamp = self._aware(occurred_at or self._clock())
            self._autonomous_action_times.append(timestamp)

    def _validate_config(self) -> None:
        if (
            type(self.config.autonomous_action_limit) is not int
            or self.config.autonomous_action_limit < 0
        ):
            raise ValueError("autonomous_action_limit no puede ser negativo")
        if (
            type(self.config.autonomous_ports_min) is not int
            or self.config.autonomous_ports_min < 0
        ):
            raise ValueError("autonomous_ports_min no puede ser negativo")
        if type(self.config.action_window_hours) is not int or self.config.action_window_hours <= 0:
            raise ValueError("action_window_hours debe ser mayor que cero")
        if type(self.config.default_ttl_min) is not int or self.config.default_ttl_min < 1:
            raise ValueError("default_ttl_min debe ser mayor que cero")
        if (
            type(self.config.max_ttl_min) is not int
            or self.config.max_ttl_min < self.config.default_ttl_min
        ):
            raise ValueError("max_ttl_min no puede ser menor que default_ttl_min")
        if (
            type(self.config.max_autonomous_age_min) is not int
            or self.config.max_autonomous_age_min < 1
        ):
            raise ValueError("max_autonomous_age_min debe ser mayor que cero")
        if not self.config.protected_hosts or any(
            not isinstance(host, str) or not host.strip() for host in self.config.protected_hosts
        ):
            raise ValueError("protected_hosts debe contener hosts no vacíos")
        thresholds = (
            self.config.medium_confidence_min,
            self.config.high_confidence_min,
            self.config.medium_score_min,
            self.config.high_score_min,
        )
        if any(
            not self._is_finite_number(threshold) or not 0 <= threshold <= 1
            for threshold in thresholds
        ):
            raise ValueError("Los umbrales deben estar entre 0 y 1")
        if self.config.medium_confidence_min > self.config.high_confidence_min:
            raise ValueError("El umbral medio de confianza no puede superar al alto")
        if self.config.medium_score_min > self.config.high_score_min:
            raise ValueError("El umbral medio de score no puede superar al alto")

    def _validate(self, proposal: ActionProposal) -> str | None:
        """Devuelve el motivo del rechazo, o None si la propuesta es válida.

        Comprueba los tipos en tiempo de ejecución porque parte de la propuesta procede
        de un modelo de lenguaje y las anotaciones no ofrecen garantías por sí solas.
        """
        if not isinstance(proposal, ActionProposal):
            return "La propuesta no tiene el tipo esperado"
        if not isinstance(proposal.action, str):
            return "La acción debe ser texto"
        if not isinstance(proposal.host_id, str):
            return "El host objetivo debe ser texto"
        if not proposal.host_id.strip():
            return "El host objetivo es obligatorio"
        if not isinstance(proposal.host_kind, HostKind):
            return "El tipo de host no es válido"
        if proposal.action != ContainmentAction.for_origin(proposal.host_kind):
            return "La acción no está permitida para ese origen"
        if type(proposal.already_contained) is not bool:
            return "El estado de contención debe ser booleano"
        if not self._is_finite_number(proposal.anomaly_score) or not (
            0 <= proposal.anomaly_score <= 1
        ):
            return "El score de anomalía debe estar entre 0 y 1"
        if type(proposal.dst_ports_distinct) is not int or proposal.dst_ports_distinct < 0:
            return "El número de puertos debe ser un entero no negativo"
        if proposal.confidence is not None and (
            not self._is_finite_number(proposal.confidence) or not 0 <= proposal.confidence <= 1
        ):
            return "La confianza debe estar entre 0 y 1"
        if not isinstance(proposal.observed_at, datetime):
            return "La fecha de la observación es obligatoria"
        if type(proposal.reversible) is not bool:
            return "La reversibilidad debe ser booleana"
        if not proposal.reversible:
            return "La acción debe ser reversible"
        if proposal.ttl_min is not None and (
            type(proposal.ttl_min) is not int
            or proposal.ttl_min < 1
            or proposal.ttl_min > self.config.max_ttl_min
        ):
            return f"El TTL debe estar entre 1 y {self.config.max_ttl_min} minutos"
        return None

    def _effective_kind(self, proposal: ActionProposal) -> HostKind:
        """Aplica la lista de la política: basta una de las dos fuentes para proteger."""
        protected = {host.strip().casefold() for host in self.config.protected_hosts}
        if proposal.host_id.strip().casefold() in protected:
            return HostKind.PROTECTED
        return proposal.host_kind

    def _deserves_attention(self, proposal: ActionProposal, kind: HostKind) -> bool:
        if proposal.anomaly_score < self.config.medium_score_min:
            return False
        # Un modelo equivocado o manipulado no debe ocultar un equipo crítico comprometido.
        if kind is HostKind.PROTECTED or proposal.confidence is None:
            return True
        return proposal.confidence >= self.config.medium_confidence_min

    @staticmethod
    def _is_finite_number(value: object) -> bool:
        return isinstance(value, Real) and not isinstance(value, bool) and isfinite(value)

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
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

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
