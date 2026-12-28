"""Puertos del orquestador: todo lo que el grafo conoce del exterior.

Las dependencias se inyectan a través de estas interfaces y se implementan en
``adapters/``. Así, el proveedor del modelo, la base de datos o el RAG pueden
sustituirse, también por simulaciones en las pruebas, sin modificar el grafo.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from app.alerts import AnomalyAlert
from app.policy import ActionProposal, PolicyDecision

from .models import AnalysisRecord, HostInfo, PreviousAlert, RetrievedContext


class ContextRetriever(Protocol):
    def retrieve(self, query: str) -> RetrievedContext:
        """Recupera incidentes y políticas relacionados con la consulta."""


class AssessmentModel(Protocol):
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        """Devuelve el texto literal del modelo; validarlo corresponde al grafo."""


class PolicyEvaluator(Protocol):
    def evaluate(self, proposal: ActionProposal) -> PolicyDecision: ...


class HostInventory(Protocol):
    def resolve(self, ip: str) -> HostInfo:
        """Identifica el host según una fuente ajena al modelo y a la alerta."""


class AlertHistory(Protocol):
    def previous(self, alert: AnomalyAlert) -> tuple[PreviousAlert, ...]:
        """Alertas recientes del mismo origen, de la más nueva a la más antigua."""


class AnalysisRecorder(Protocol):
    def record(self, record: AnalysisRecord) -> None: ...


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class AgentDependencies:
    retriever: ContextRetriever
    model: AssessmentModel | None  # None: se decide solo con reglas
    policy: PolicyEvaluator
    inventory: HostInventory
    recorder: AnalysisRecorder
    clock: Callable[[], datetime] = field(default=utc_now)
    history: AlertHistory | None = None
