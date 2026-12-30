"""Nodos del grafo de análisis de alertas.

Cada nodo devuelve únicamente los campos que incorpora al estado. Los fallos
previsibles no se propagan como excepciones: fijan un estado terminal (``failed`` o
``invalid_input``) que conduce al registro del resultado sin generar una propuesta.
La indisponibilidad del RAG es la excepción, pues el análisis continúa con la
confianza limitada.

De los errores externos solo se conserva el tipo, porque el mensaje de un SDK puede
contener datos de la petición o credenciales.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime
from ipaddress import ip_address

from pydantic import ValidationError

from app.alerts import AnomalyAlert
from app.policy import ActionProposal, ContainmentAction, DecisionType, PolicyDecision

from .config import AgentConfig
from .models import (
    AnalysisRecord,
    AnalysisStatus,
    HostInfo,
    LLMAssessment,
    PreviousAlert,
    RetrievedContext,
)
from .ports import AgentDependencies
from .prompts import build_rag_query, build_system_prompt, build_user_prompt
from .state import AgentState

log = logging.getLogger(__name__)


class InvalidAssessment(ValueError):
    """La respuesta del modelo incumple el contrato o cita fuentes inexistentes."""


class AlertNodes:
    def __init__(self, deps: AgentDependencies, config: AgentConfig) -> None:
        self.deps = deps
        self.config = config
        self.system_prompt = build_system_prompt(config)

    def receive_alert(self, state: AgentState) -> dict:
        """Valida la alerta e identifica su origen en el inventario."""
        raw = state.get("raw_alert")
        try:
            alert = parse_alert(raw)
        except ValidationError as error:
            return _invalid_input(validation_summary(error))
        except TypeError:
            return _invalid_input(f"tipo no admitido ({type(raw).__name__})")
        except Exception as error:
            return _invalid_input(type(error).__name__)

        try:
            host = self.deps.inventory.resolve(alert.source_ip)
        except Exception as error:
            log.warning(
                "Inventario no disponible para %s: %s", alert.alert_id, type(error).__name__
            )
            return _failed(
                f"No se pudo consultar el inventario de hosts ({type(error).__name__})",
                alert=alert,
            )
        if not isinstance(host, HostInfo) or not _same_ip(host.ip, alert.source_ip):
            return _failed(
                "El inventario devolvió un host que no corresponde a la alerta", alert=alert
            )
        return {"alert": alert, "host": host}

    def retrieve_context(self, state: AgentState) -> dict:
        """Recupera incidentes y políticas relacionados; su ausencia no es terminal."""
        alert = state["alert"]
        query = build_rag_query(alert, self.config)
        try:
            context = self.deps.retriever.retrieve(query)
            if not isinstance(context, RetrievedContext):
                raise TypeError("El RAG devolvió un resultado sin el tipo esperado")
        except Exception as error:
            # El análisis continúa sin contexto; generate_proposal limita la confianza.
            log.warning("RAG no disponible para %s: %s", alert.alert_id, type(error).__name__)
            return {
                "context": RetrievedContext(query=query, relevant=False),
                "rag_available": False,
                "errors": [f"RAG no disponible ({type(error).__name__}); se analizó sin contexto"],
            }
        return {"context": context, "rag_available": True}

    def analyze(self, state: AgentState) -> dict:
        """Solicita la valoración al modelo y descarta cualquier respuesta no conforme."""
        if self.deps.model is None:
            return {
                "assessment": None,
                "errors": ["Modelo de lenguaje no configurado; se aplicaron solo las reglas"],
            }
        alert, context = state["alert"], state["context"]
        previous, errors = self._previous_alerts(alert)
        user_prompt = build_user_prompt(
            alert, state["host"], previous, context, state["rag_available"], self.config
        )
        try:
            raw = self.deps.model.complete(self.system_prompt, user_prompt)
        except Exception as error:
            log.warning("El modelo falló para %s: %s", alert.alert_id, type(error).__name__)
            return _failed(f"El modelo no respondió ({type(error).__name__})", *errors)
        try:
            assessment = self.parse_assessment(raw, context)
        except InvalidAssessment as error:
            log.warning("Respuesta inválida del modelo para %s: %s", alert.alert_id, error)
            return _failed(f"Respuesta inválida del modelo: {error}", *errors)
        return {"assessment": assessment, "errors": errors}

    def _previous_alerts(
        self, alert: AnomalyAlert
    ) -> tuple[tuple[PreviousAlert, ...] | None, list[str]]:
        """Consulta el historial del origen; si falla, el análisis continúa sin él."""
        if self.deps.history is None:
            return None, []
        try:
            return self.deps.history.previous(alert), []
        except Exception as error:
            log.warning("Historial no disponible para %s: %s", alert.alert_id, type(error).__name__)
            return None, [f"Historial de alertas no disponible ({type(error).__name__})"]

    def parse_assessment(self, raw: object, context: RetrievedContext) -> LLMAssessment:
        """Valida la respuesta y comprueba que los precedentes citados existen.

        Una cita ajena al contexto recuperado invalida la respuesta completa: si la
        evidencia es inventada, la confianza que la acompaña tampoco es fiable.
        """
        if not isinstance(raw, str):
            raise InvalidAssessment(f"se esperaba texto y llegó {type(raw).__name__}")
        if len(raw) > self.config.max_response_chars:
            raise InvalidAssessment(f"supera los {self.config.max_response_chars} caracteres")
        try:
            assessment = LLMAssessment.model_validate_json(raw)
        except ValidationError as error:
            raise InvalidAssessment(validation_summary(error)) from error
        retrieved = {doc.doc_id for doc in context.documents}
        invented = [doc_id for doc_id in assessment.precedent_ids if doc_id not in retrieved]
        if invented:
            raise InvalidAssessment(
                "cita precedentes que el RAG no devolvió: " + ", ".join(invented)
            )
        return assessment

    def generate_proposal(self, state: AgentState) -> dict:
        """Combina la valoración del modelo con datos de fuentes confiables."""
        alert = state["alert"]
        host = state["host"]
        assessment = state["assessment"]
        confidence = assessment.confidence if assessment else None
        if confidence is not None and not state["rag_available"]:
            confidence = min(confidence, self.config.degraded_confidence_cap)
        # El modelo solo gradúa la confianza y el TTL. La acción, el objetivo y su protección
        # proceden del inventario; el score, de la alerta.
        proposal = ActionProposal(
            action=ContainmentAction.for_origin(host.kind).value,
            host_id=host.name or alert.source_ip,
            anomaly_score=alert.anomaly_score,
            dst_ports_distinct=alert.features.dst_ports_distinct,
            confidence=confidence,
            ttl_min=assessment.ttl_min if assessment else None,
            reversible=True,
            observed_at=alert.observed_at,
            host_kind=host.kind,
        )
        return {"proposal": proposal}

    def evaluate_policy(self, state: AgentState) -> dict:
        """Somete la propuesta al motor de políticas; sin su decisión no hay acción."""
        try:
            decision = self.deps.policy.evaluate(state["proposal"])
        except Exception as error:
            log.warning("El Policy Engine falló: %s", type(error).__name__)
            return _failed(f"El Policy Engine falló ({type(error).__name__})")
        if not isinstance(decision, PolicyDecision):
            return _failed("El Policy Engine devolvió una decisión sin el tipo esperado")
        return {"decision": decision, "status": AnalysisStatus.COMPLETED}

    def record_result(self, state: AgentState) -> dict:
        """Persiste el resultado, sea cual sea el camino que siguió el análisis."""
        # A diferencia de los demás nodos, aquí el error se propaga: una decisión que no
        # quedó registrada no puede auditarse y, por tanto, no debe ejecutarse.
        record = build_record(state, self.deps.clock())
        self.deps.recorder.record(record)
        log.info(
            "Análisis %s de la alerta %s: %s%s",
            record.analysis_id,
            record.alert_id,
            record.status,
            f" ({record.decision_type})" if record.decision_type else "",
        )
        return {"record": record}


def parse_alert(raw: object) -> AnomalyAlert:
    """Normaliza las representaciones admitidas de una alerta validando siempre el contrato."""
    if isinstance(raw, AnomalyAlert):
        # El tipo no acredita la validación: model_construct() crea instancias sin
        # ejecutar los validadores.
        return AnomalyAlert.model_validate(raw.model_dump())
    if isinstance(raw, (str, bytes, bytearray)):
        return AnomalyAlert.model_validate_json(raw)
    if isinstance(raw, Mapping):
        return AnomalyAlert.model_validate(dict(raw))
    raise TypeError(type(raw).__name__)


def build_record(state: AgentState, finished_at: datetime) -> AnalysisRecord:
    """Consolida el estado final, que puede estar incompleto si el análisis se detuvo.

    Un análisis sin decisión se registra siempre como fallido, aunque su estado indique
    lo contrario.
    """
    errors = list(state.get("errors", []))
    status = state.get("status")
    decision = state.get("decision")
    if status is None or (status is AnalysisStatus.COMPLETED and decision is None):
        status = AnalysisStatus.FAILED
        errors.append("El análisis terminó sin una decisión del Policy Engine")

    alert = state.get("alert")
    host = state.get("host")
    context = state.get("context")
    assessment = state.get("assessment")
    proposal = state.get("proposal")
    return AnalysisRecord(
        analysis_id=state["analysis_id"],
        alert_id=alert.alert_id if alert else None,
        status=status,
        started_at=state["started_at"],
        finished_at=finished_at,
        host_ip=alert.source_ip if alert else None,
        host_name=host.name if host else None,
        anomaly_score=alert.anomaly_score if alert else None,
        rag_available=state.get("rag_available", False),
        context_doc_ids=tuple(doc.doc_id for doc in context.documents) if context else (),
        action=proposal.action if proposal else None,
        confidence=proposal.confidence if proposal else None,
        model_confidence=assessment.confidence if assessment else None,
        proposed_ttl_min=assessment.ttl_min if assessment else None,
        rationale=assessment.rationale if assessment else None,
        precedent_ids=assessment.precedent_ids if assessment else (),
        decision_type=decision.decision.type if decision else None,
        decision_reason=decision.decision.reason if decision else None,
        decision_ttl_min=decision.decision.ttl_min if decision else None,
        # Una alerta escalada no designa a ningún equipo como objetivo de contención.
        target_host_id=(
            host.host_id
            if host and decision and decision.decision.type is not DecisionType.ESCALATED
            else None
        ),
        evaluated_at=decision.evaluated_at if decision else None,
        autonomous_actions_in_window=(decision.autonomous_actions_in_window if decision else None),
        errors=tuple(errors),
    )


def validation_summary(error: ValidationError, limit: int = 5) -> str:
    """Resume los campos inválidos sin reproducir los valores recibidos."""
    parts = [
        f"{'.'.join(str(part) for part in item['loc']) or 'raíz'}: {item['msg']}"
        for item in error.errors(include_url=False, include_input=False)[:limit]
    ]
    return "; ".join(parts)


def _same_ip(a: str, b: str) -> bool:
    try:
        return ip_address(a) == ip_address(b)
    except ValueError:
        return False


def _invalid_input(reason: str) -> dict:
    return {
        "status": AnalysisStatus.INVALID_INPUT,
        "errors": [f"La alerta no cumple el contrato AnomalyAlert: {reason}"],
    }


def _failed(reason: str, *earlier: str, **values) -> dict:
    return {"status": AnalysisStatus.FAILED, "errors": [*earlier, reason], **values}
