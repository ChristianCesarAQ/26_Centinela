"""Parámetros del orquestador, derivados de la política de contención."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from app.policy import PolicyConfig

_POLICY = PolicyConfig()


@dataclass(frozen=True)
class AgentConfig:
    """Límites que el agente aplica antes de consultar al motor de políticas."""

    # Sin RAG el modelo carece de precedentes con los que contrastar la alerta. El tope
    # queda por debajo de la confianza alta para que ningún análisis degradado pueda
    # derivar en un aislamiento autónomo (política de contención, punto 7).
    degraded_confidence_cap: float = round(_POLICY.high_confidence_min - 0.01, 4)
    # Solo gradúan el score en la consulta al RAG ("alto", "medio" o "bajo").
    high_score_min: float = _POLICY.high_score_min
    medium_score_min: float = _POLICY.medium_score_min
    # Se comunica al modelo como referencia; quien lo hace cumplir es el motor de políticas.
    max_ttl_min: int = _POLICY.max_ttl_min
    max_document_chars: int = 4000   # por documento de contexto
    max_response_chars: int = 8000   # una respuesta mayor se rechaza sin interpretarla

    def __post_init__(self) -> None:
        for name in ("degraded_confidence_cap", "high_score_min", "medium_score_min"):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not isfinite(value)
                or not 0 <= value <= 1
            ):
                raise ValueError(f"{name} debe ser un número finito entre 0 y 1")
        if self.medium_score_min > self.high_score_min:
            raise ValueError("medium_score_min no puede superar a high_score_min")
        for name in ("max_ttl_min", "max_document_chars", "max_response_chars"):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} debe ser un entero mayor que cero")

    @classmethod
    def for_policy(cls, policy: PolicyConfig, **overrides) -> "AgentConfig":
        """Deriva los límites de una política concreta para que ambos no diverjan."""
        values = {
            "degraded_confidence_cap": max(0.0, round(policy.high_confidence_min - 0.01, 4)),
            "high_score_min": policy.high_score_min,
            "medium_score_min": policy.medium_score_min,
            "max_ttl_min": policy.max_ttl_min,
        }
        values.update(overrides)
        return cls(**values)
