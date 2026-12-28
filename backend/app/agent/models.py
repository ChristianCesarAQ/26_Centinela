"""Modelos que delimitan qué información puede entrar y salir del orquestador.

Los datos externos (contexto, inventario y respuesta del modelo) se validan contra
estos contratos antes de influir en una decisión.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.alerts import HostKind
from app.policy import DecisionType

Confidence = Annotated[float, Field(ge=0, le=1)]
DocId = Annotated[str, Field(min_length=1, max_length=128)]


class AnalysisStatus(StrEnum):
    COMPLETED = "completed"  # el motor de políticas emitió una decisión
    FAILED = "failed"  # falló una dependencia y no existe decisión
    INVALID_INPUT = "invalid_input"  # la alerta no cumple el contrato AnomalyAlert


class ContextDocument(BaseModel):
    """Documento de la base de conocimiento que se incluye en el prompt."""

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
    """Identidad del host según el inventario; el modelo no puede influir en ella."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ip: str
    host_id: int | None = None
    name: str | None = None  # nombre canónico que contrasta el motor de políticas
    kind: HostKind


class PreviousAlert(BaseModel):
    """Resumen de una alerta anterior del mismo origen."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    observed_at: datetime
    anomaly_score: float
    dst_ports_distinct: int
    dst_ips_distinct: int
    failed_connections: int | None = None


class LLMAssessment(BaseModel):
    """Única respuesta admisible del modelo de lenguaje.

    Su influencia se limita a la confianza, el TTL, la justificación y los precedentes
    citados. El host, el score y la reversibilidad proceden de fuentes confiables, por
    lo que una respuesta manipulada no puede redirigir la contención.
    """

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)

    action: Literal["quarantine_host"]
    confidence: Confidence
    ttl_min: int | None = Field(default=None, ge=1)  # el máximo lo impone el motor de políticas
    rationale: str = Field(min_length=1, max_length=2000)
    precedent_ids: tuple[DocId, ...] = Field(default=(), max_length=10)


class AnalysisRecord(BaseModel):
    """Resultado de un análisis, con la evidencia necesaria para auditarlo.

    Conserva por separado la confianza que emitió el modelo y la que recibió el motor
    de políticas, para poder explicar cualquier ajuste. No contiene secretos: de las
    excepciones externas solo se guarda el tipo, nunca el mensaje.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    analysis_id: UUID
    alert_id: UUID | None
    status: AnalysisStatus
    started_at: datetime
    finished_at: datetime
    host_ip: str | None = None  # origen de la actividad
    host_name: str | None = None
    anomaly_score: float | None = None
    rag_available: bool = False
    context_doc_ids: tuple[str, ...] = ()
    action: str | None = None
    confidence: float | None = None  # la que evaluó el motor de políticas
    model_confidence: float | None = None  # la que emitió el modelo, sin límites aplicados
    proposed_ttl_min: int | None = None
    rationale: str | None = None
    precedent_ids: tuple[str, ...] = ()
    decision_type: DecisionType | None = None
    decision_reason: str | None = None
    decision_ttl_min: int | None = None
    target_host_id: int | None = None
    evaluated_at: datetime | None = None
    autonomous_actions_in_window: int | None = None
    errors: tuple[str, ...] = ()
