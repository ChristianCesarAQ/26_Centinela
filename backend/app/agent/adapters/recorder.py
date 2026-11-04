"""Adaptadores para registrar resultados de análisis"""

from __future__ import annotations

import logging

from app.db.models import AgentAnalysis, AuditEvent, PolicyDecision
from app.db.repository import transition_alert
from sqlalchemy.orm import Session

from ..models import AnalysisRecord


class LoggingAnalysisRecorder:
    """Escribe cada resultado como una línea JSON en el log del backend."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self._log = logger or logging.getLogger("app.agent.bitacora")

    def record(self, record: AnalysisRecord) -> None:
        self._log.info(record.model_dump_json())


class InMemoryAnalysisRecorder:
    """Guarda los resultados en una lista; útil para pruebas y demostraciones."""

    def __init__(self) -> None:
        self.records: list[AnalysisRecord] = []

    def record(self, record: AnalysisRecord) -> None:
        self.records.append(record)


class PostgreSQLAnalysisRecorder:
    """Persiste análisis, decisión y estado dentro de la sesión de la alerta."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record(self, record: AnalysisRecord) -> None:
        analysis = AgentAnalysis(
            analysis_id=record.analysis_id,
            alert_id=record.alert_id,
            status=record.status.value,
            started_at=record.started_at,
            finished_at=record.finished_at,
            rag_available=record.rag_available,
            context_doc_ids=list(record.context_doc_ids),
            action=record.action,
            confidence=record.confidence,
            model_confidence=record.model_confidence,
            proposed_ttl_min=record.proposed_ttl_min,
            rationale=record.rationale,
            precedent_ids=list(record.precedent_ids),
            target_host_id=record.target_host_id,
            evaluated_at=record.evaluated_at,
            autonomous_actions_in_window=record.autonomous_actions_in_window,
            decision_type=record.decision_type.value if record.decision_type else None,
            decision_reason=record.decision_reason,
            decision_ttl_min=record.decision_ttl_min,
            errors=list(record.errors),
        )
        self._session.add(analysis)
        self._session.flush()

        if record.decision_type is None or record.alert_id is None:
            return

        decision = PolicyDecision(
            alert_id=record.alert_id,
            target_host_id=record.target_host_id,
            proposed_action=record.action or "",
            confidence=record.confidence,
            reversible=True,
            ttl_min=record.decision_ttl_min,
            decision_type=record.decision_type.value,
            reason=record.decision_reason or "",
            evaluated_at=record.evaluated_at,
            autonomous_actions_in_window=record.autonomous_actions_in_window or 0,
        )
        self._session.add(decision)
        self._session.flush()
        analysis.decision_id = decision.decision_id
        self._session.add(AuditEvent(
            event_type="policy_decision_recorded",
            entity_type="alert",
            entity_id=str(record.alert_id),
        ))
        target_status = {
            "autonomous": "approved",
            "approval_required": "pending_approval",
            "log_only": "logged",
            "rejected": "rejected",
        }[record.decision_type.value]
        transition_alert(
            self._session,
            record.alert_id,
            target_status,
            record.decision_reason,
        )
