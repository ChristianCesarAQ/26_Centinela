"""Modelos de entrada, configuración y salida del motor de políticas."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class DecisionType(StrEnum):
    """Grado de autorización que el motor concede a una propuesta."""

    AUTONOMOUS = "autonomous"
    APPROVAL_REQUIRED = "approval_required"
    LOG_ONLY = "log_only"
    REJECTED = "rejected"


@dataclass(frozen=True)
class ActionProposal:
    """Solicitud de contención pendiente de evaluar.

    ``host_exists`` y ``host_protected`` proceden del inventario y ``anomaly_score``, del
    sensor. El modelo de lenguaje solo aporta la confianza y el TTL.
    """

    action: str
    host_id: str
    anomaly_score: float
    confidence: float
    ttl_min: int | None
    reversible: bool
    host_exists: bool = True
    host_protected: bool = False


@dataclass(frozen=True)
class PolicyConfig:
    """Límites y umbrales de la política de contención.

    ``protected_hosts`` complementa la protección marcada en el inventario: basta con
    que una de las dos fuentes proteja al host para impedir su aislamiento.
    """

    protected_hosts: frozenset[str] = field(
        default_factory=lambda: frozenset(
            {"gateway", "dns", "backend", "sensor"})
    )
    autonomous_action_limit: int = 3
    action_window_hours: int = 1
    default_ttl_min: int = 30
    max_ttl_min: int = 30
    medium_confidence_min: float = 0.60
    high_confidence_min: float = 0.85
    medium_score_min: float = 0.40
    high_score_min: float = 0.70


@dataclass(frozen=True)
class Decision:
    type: DecisionType
    reason: str
    action: str
    host_id: str
    ttl_min: int | None = None


@dataclass(frozen=True)
class PolicyDecision:
    decision: Decision
    evaluated_at: datetime
    autonomous_actions_in_window: int
