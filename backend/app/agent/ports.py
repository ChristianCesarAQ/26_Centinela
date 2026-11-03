"""Puertos del orquestador: lo único que el grafo sabe de los demás módulos

Cada dependencia externa se recibe con una de estas interfaces. Las
implementaciones actuales viven en adapters/; cuando exista PostgreSQL basta
con escribir otro adaptador que cumpla la misma interfaz.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol

from app.policy import ActionProposal, PolicyDecision

from .models import AnalysisRecord, HostInfo, RetrievedContext


class ContextRetriever(Protocol):
    def retrieve(self, query: str) -> RetrievedContext:
        """Incidentes y políticas relacionados con la consulta."""


class AssessmentModel(Protocol):
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        """Texto sin procesar del modelo; el grafo lo valida, no el adaptador."""


class PolicyEvaluator(Protocol):
    def evaluate(self, proposal: ActionProposal) -> PolicyDecision: ...


class HostInventory(Protocol):
    def resolve(self, ip: str) -> HostInfo:
        """Nombre canónico y existencia del host según una fuente confiable."""


class AnalysisRecorder(Protocol):
    def record(self, record: AnalysisRecord) -> None: ...


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class AgentDependencies:
    retriever: ContextRetriever
    model: AssessmentModel
    policy: PolicyEvaluator
    inventory: HostInventory
    recorder: AnalysisRecorder
    clock: Callable[[], datetime] = field(default=utc_now)
