"""Contratos HTTP de la API operativa.

Se mantienen separados de los modelos de persistencia para que el esquema de la base
de datos pueda evolucionar sin alterar las respuestas públicas.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AlertStatus(StrEnum):
    RECEIVED = "received"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    CONTAINED = "contained"
    REVERTED = "reverted"
    LOGGED = "logged"
    ANALYSIS_FAILED = "analysis_failed"
    ESCALATED = "escalated"
    RESOLVED = "resolved"


class ActionStatus(StrEnum):
    PENDING = "pending"
    EXECUTED = "executed"
    FAILED = "failed"
    RELEASED = "released"


class PageQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    comment: str | None = Field(default=None, max_length=2000)


class HostItem(BaseModel):
    host_id: int
    ip_address: str
    hostname: str | None
    is_protected: bool
    is_registered: bool
    status: str
    active_alerts: int
    last_seen: datetime
    # Solo en cuarentena: distingue un aislamiento real de uno simulado.
    containment_simulated: bool | None = None


class HostDetail(HostItem):
    alerts: list[AlertItem]
    actions: list[ActionItem]


class DecisionItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    decision_id: int
    decision_type: str
    confidence: float | None
    proposed_action: str
    ttl_min: int | None
    reason: str
    evaluated_at: datetime
    action_host_id: int | None = None
    action_host_name: str | None = None


class AlertItem(BaseModel):
    alert_id: UUID
    sensor_id: int
    host_id: int
    source_ip: str | None = None
    source_hostname: str | None = None
    target_ip: str
    target_hostname: str | None = None
    origin_kind: str | None = None
    priority: str
    anomaly_score: float
    status: str
    observed_at: datetime
    received_at: datetime
    is_read: bool = False
    decision: DecisionItem | None = None


class AlertDetail(AlertItem):
    features: dict[str, int | float]
    usual_max: dict[str, int] | None
    analyses: list[dict[str, object]]
    reviews: list[dict[str, object]]
    actions: list[ActionItem]
    history: list[dict[str, object]]
    audit_events: list[AuditItem]


class ActionItem(BaseModel):
    action_id: int
    decision_id: int
    alert_id: UUID
    host_id: int | None
    action_type: str
    status: str
    requested_at: datetime
    executed_at: datetime | None
    released_at: datetime | None
    ttl_min: int | None
    expires_at: datetime | None
    result: str | None
    simulated: bool | None


class ContainmentMode(BaseModel):
    simulated: bool


class AuditItem(BaseModel):
    audit_id: int
    user_id: int | None
    event_type: str
    entity_type: str
    entity_id: str
    occurred_at: datetime


class PageResponse(BaseModel):
    items: list[object]
    page: int
    page_size: int
    total: int


class ReviewResponse(BaseModel):
    alert_id: UUID
    decision_id: int
    action_id: int | None
    alert_status: str
    action_status: str | None


class AlertStatusResponse(BaseModel):
    alert_id: UUID
    alert_status: str
