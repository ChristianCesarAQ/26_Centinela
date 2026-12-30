"""Modelos de entrada, configuración y salida del motor de políticas."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from app.alerts import HostKind


class ContainmentAction(StrEnum):
    """Contención que corresponde a cada origen."""

    QUARANTINE_HOST = "quarantine_host"  # aislar un equipo propio
    BLOCK_IP = "block_ip"  # bloquear una dirección externa en el firewall

    @classmethod
    def for_origin(cls, kind: HostKind) -> ContainmentAction:
        return cls.BLOCK_IP if kind is HostKind.EXTERNAL else cls.QUARANTINE_HOST


class DecisionType(StrEnum):
    """Grado de autorización que el motor concede a una propuesta."""

    AUTONOMOUS = "autonomous"
    APPROVAL_REQUIRED = "approval_required"
    LOG_ONLY = "log_only"
    ESCALATED = "escalated"  # no hay contención posible: corresponde a una persona
    REJECTED = "rejected"


@dataclass(frozen=True)
class ActionProposal:
    """Solicitud de contención pendiente de evaluar.

    ``host_id`` es el origen de la actividad. ``host_kind`` procede del inventario;
    ``anomaly_score`` y ``dst_ports_distinct``, del sensor. El modelo de lenguaje solo aporta
    la confianza y el TTL; ``confidence`` es None cuando no hubo valoración del modelo.
    """

    action: str
    host_id: str
    anomaly_score: float
    dst_ports_distinct: int
    confidence: float | None
    ttl_min: int | None
    reversible: bool
    observed_at: datetime
    host_kind: HostKind = HostKind.REGISTERED
    already_contained: bool = False


@dataclass(frozen=True)
class PolicyConfig:
    """Límites y umbrales de la política de contención.

    ``protected_hosts`` complementa la protección marcada en el inventario: basta con
    que una de las dos fuentes proteja al host para impedir su aislamiento.
    """

    protected_hosts: frozenset[str] = field(
        default_factory=lambda: frozenset({"gateway", "dns", "backend", "sensor"})
    )
    autonomous_action_limit: int = 3
    action_window_hours: int = 1
    default_ttl_min: int = 30
    max_ttl_min: int = 30
    # Una alerta puede analizarse mucho después de ocurrir, tras una caída del modelo o de
    # la red. Pasado este tiempo, la situación del host puede ser otra.
    max_autonomous_age_min: int = 15
    medium_confidence_min: float = 0.60
    high_confidence_min: float = 0.85
    medium_score_min: float = 0.40
    high_score_min: float = 0.70
    # Con pocos puertos, un barrido y un equipo de monitorización son casi iguales, y la
    # confianza del modelo no los distingue: véase docs/evaluacion.md.
    autonomous_ports_min: int = 15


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
