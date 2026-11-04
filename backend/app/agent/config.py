"""Configuración del orquestador"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from app.policy import PolicyConfig

_POLICY = PolicyConfig()


@dataclass(frozen=True)
class AgentConfig:
    # Sin RAG el modelo no puede comparar con incidentes previos (política,
    # punto 7): la confianza se limita para que como mucho pida aprobación.
    degraded_confidence_cap: float = round(_POLICY.high_confidence_min - 0.01, 4)
    # Solo para describir el score en la consulta al RAG ("alto", "medio", "bajo").
    high_score_min: float = _POLICY.high_score_min
    medium_score_min: float = _POLICY.medium_score_min
    max_ttl_min: int = _POLICY.max_ttl_min  # solo se informa al modelo; lo valida el Policy Engine
    max_document_chars: int = 4000   # texto de cada documento que se envía al modelo
    max_response_chars: int = 8000   # respuestas más largas se rechazan sin parsear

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
        """Configuración alineada con los umbrales de un PolicyConfig concreto."""
        values = {
            "degraded_confidence_cap": max(0.0, round(policy.high_confidence_min - 0.01, 4)),
            "high_score_min": policy.high_score_min,
            "medium_score_min": policy.medium_score_min,
            "max_ttl_min": policy.max_ttl_min,
        }
        values.update(overrides)
        return cls(**values)
