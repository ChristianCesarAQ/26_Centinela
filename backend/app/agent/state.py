"""Estado compartido por los nodos del grafo."""

from __future__ import annotations

import operator
from datetime import datetime
from typing import Annotated, TypedDict
from uuid import UUID

from app.alerts import AnomalyAlert
from app.policy import ActionProposal, PolicyDecision

from .models import AnalysisRecord, AnalysisStatus, HostInfo, LLMAssessment, RetrievedContext


class AgentState(TypedDict, total=False):
    # Entrada: la establece AlertAgent.analyze.
    analysis_id: UUID
    started_at: datetime
    raw_alert: object  # sin validar: AnomalyAlert, JSON o diccionario

    # Resultados parciales: cada nodo incorpora los suyos.
    alert: AnomalyAlert
    host: HostInfo  # origen de la actividad
    context: RetrievedContext
    rag_available: bool
    assessment: LLMAssessment | None  # None si no hay un modelo configurado
    proposal: ActionProposal
    decision: PolicyDecision
    status: AnalysisStatus  # su presencia pone fin al análisis
    errors: Annotated[list[str], operator.add]  # se acumulan; los demás campos se reemplazan
    record: AnalysisRecord
