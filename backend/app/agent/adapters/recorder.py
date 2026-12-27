"""Destinos en los que se registra el resultado de un análisis."""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.db.models import AgentAnalysis, AuditEvent, PolicyDecision
from app.db.repository import transition_alert

from ..models import AnalysisRecord


class LoggingAnalysisRecorder:
    """Emite cada resultado como una línea JSON en el registro del backend."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self._log = logger or logging.getLogger("app.agent.bitacora")

    def record(self, record: AnalysisRecord) -> None:
        self._log.info(record.model_dump_json())


class InMemoryAnalysisRecorder:
    """Conserva los resultados en memoria para pruebas y demostraciones."""

    def __init__(self) -> None:
        self.records: list[AnalysisRecord] = []

    def record(self, record: AnalysisRecord) -> None:
        self.records.append(record)


class PostgreSQLAnalysisRecorder:
    """Persiste el análisis, la decisión y el nuevo estado de la alerta.

    Las tres escrituras comparten la transacción del llamador, de modo que nunca existe
    una decisión sin su análisis ni una alerta cuyo estado no la refleje. Un análisis
    sin decisión se guarda igualmente, sin modificar el estado de la alerta.
    """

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
        self._session.add(
            AuditEvent(
                event_type="policy_decision_recorded",
                entity_type="alert",
                entity_id=str(record.alert_id),
            )
        )
        target_status = {
            "autonomous": "approved",
            "approval_required": "pending_approval",
            "log_only": "logged",
            "escalated": "escalated",
            "rejected": "rejected",
        }[record.decision_type.value]
        transition_alert(
            self._session,
            record.alert_id,
            target_status,
            record.decision_reason,
        )
