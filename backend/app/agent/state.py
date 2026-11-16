"""Estado tipado que recorre el grafo"""

from __future__ import annotations

import operator
from datetime import datetime
from typing import Annotated, TypedDict
from uuid import UUID

from app.alerts import AnomalyAlert
from app.policy import ActionProposal, PolicyDecision

from .models import AnalysisRecord, AnalysisStatus, HostInfo, LLMAssessment, RetrievedContext


class AgentState(TypedDict, total=False):
    # Lo fija AlertAgent.analyze antes de iniciar el grafo.
    analysis_id: UUID
    started_at: datetime
    raw_alert: object  # AnomalyAlert, JSON o dict; recibir_alerta lo valida

    # Lo agrega cada nodo.
    alert: AnomalyAlert
    host: HostInfo  # endpoint afectado
    source_host: HostInfo  # actor al que se dirigiría una acción
    context: RetrievedContext
    rag_available: bool
    assessment: LLMAssessment
    proposal: ActionProposal
    decision: PolicyDecision
    status: AnalysisStatus  # si un nodo la fija antes de evaluar_politica, el flujo termina
    errors: Annotated[list[str], operator.add]
    record: AnalysisRecord
