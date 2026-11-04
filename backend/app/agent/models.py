"""Modelos tipados del orquestador de alertas

Todo lo que entra al grafo desde fuera (alerta, contexto, inventario, respuesta
del modelo) se convierte en uno de estos modelos antes de usarse.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.policy import DecisionType

Confidence = Annotated[float, Field(ge=0, le=1)]
DocId = Annotated[str, Field(min_length=1, max_length=128)]


class AnalysisStatus(StrEnum):
    COMPLETED = "completed"          # la propuesta pasó por el Policy Engine
    FAILED = "failed"                # error del modelo, del inventario o de la política: no hay decisión
    INVALID_INPUT = "invalid_input"  # la alerta no cumple el contrato AnomalyAlert


class ContextDocument(BaseModel):
    """Documento del RAG que recibe el modelo"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    doc_id: str = Field(min_length=1)
    title: str
    kind: str
    rank: int = Field(ge=1)
    semantic_similarity: float | None = None
    text: str


class RetrievedContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    query: str
    relevant: bool
    documents: tuple[ContextDocument, ...] = ()


class HostInfo(BaseModel):
    """Resultado del inventario confiable; nunca proviene del modelo"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ip: str
    host_id: int | None = None
    name: str | None = None  # nombre canónico que entiende el Policy Engine
    exists: bool
    is_protected: bool = False


class LLMAssessment(BaseModel):
    """Única salida aceptada del modelo

    El modelo solo opina sobre la confianza, el TTL y la justificación. El host,
    el score y la reversibilidad se toman de la alerta y del inventario.
    """

    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, allow_inf_nan=False)

    action: Literal["quarantine_host"]
    confidence: Confidence
    ttl_min: int | None = Field(default=None, ge=1)  # el máximo lo valida el Policy Engine
    rationale: str = Field(min_length=1, max_length=2000)
    precedent_ids: tuple[DocId, ...] = Field(default=(), max_length=10)


class AnalysisRecord(BaseModel):
    """Resultado de un análisis para la bitácora

    Es el contrato con la futura tabla de PostgreSQL: campos planos y sin
    secretos. Los errores solo guardan el tipo de excepción, no su mensaje.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    analysis_id: UUID
    alert_id: UUID | None
    status: AnalysisStatus
    started_at: datetime
    finished_at: datetime
    host_ip: str | None = None
    host_name: str | None = None
    anomaly_score: float | None = None
    rag_available: bool = False
    context_doc_ids: tuple[str, ...] = ()
    action: str | None = None
    confidence: float | None = None  # la que recibió el Policy Engine
    model_confidence: float | None = None  # la que dio el modelo, antes de topes
    proposed_ttl_min: int | None = None
    rationale: str | None = None
    precedent_ids: tuple[str, ...] = ()
    decision_type: DecisionType | None = None
    decision_reason: str | None = None
    decision_ttl_min: int | None = None
    decision_id: int | None = None
    target_host_id: int | None = None
    evaluated_at: datetime | None = None
    autonomous_actions_in_window: int | None = None
    errors: tuple[str, ...] = ()
