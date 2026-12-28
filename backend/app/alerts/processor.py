"""Procesamiento en segundo plano de las alertas en cola: análisis, decisión y contención."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agent import AgentDependencies, AlertAgent
from app.agent.adapters import (
    KnowledgeBaseRetriever,
    PerCallAlertHistory,
    PerCallHostInventory,
    PostgreSQLAnalysisRecorder,
    PostgreSQLPolicyEvaluator,
    UnavailableRetriever,
)
from app.agent.models import AnalysisStatus
from app.agent.ports import AssessmentModel, utc_now
from app.db.models import AuditEvent, PolicyDecision
from app.db.repository import InvalidAlertTransition, transition_alert
from app.mcp import (
    ActionExecutionError,
    CommandSigner,
    SignedCommandExecutor,
    create_signed_action,
    execute_persisted_action,
    quarantine_executor_from_env,
)
from app.policy import DecisionType, PolicyConfig
from app.rag import KnowledgeBase

from . import queue
from .queue import Claim
from .service import load_alert

log = logging.getLogger(__name__)

# Dos hilos evitan que una respuesta lenta del modelo detenga el resto de la cola.
WORKERS = 2
IDLE_WAIT_S = 1
ERROR_WAIT_S = 5

Containment = tuple[CommandSigner, SignedCommandExecutor]


class AnalysisFailed(Exception):
    """El intento no produjo una decisión; ``retryable`` indica si repetirlo tiene sentido."""

    def __init__(self, reason: str, *, retryable: bool = True) -> None:
        super().__init__(reason)
        self.retryable = retryable


def containment_from_env() -> Containment:
    signer = CommandSigner.from_env()
    return signer, SignedCommandExecutor(signer, quarantine_executor_from_env())


class AlertProcessor:
    """Consume la cola de análisis.

    Sin ``model`` las alertas se resuelven solo con reglas, que nunca autorizan un
    aislamiento autónomo. ``lease`` debe superar la duración máxima de un análisis; de lo
    contrario, otro proceso lo repetiría mientras sigue en curso.
    """

    def __init__(
        self,
        session_factory: Callable[[], Session],
        *,
        knowledge_base: KnowledgeBase | None,
        model: AssessmentModel | None,
        lease: timedelta,
        containment: Callable[[], Containment] = containment_from_env,
        policy: PolicyConfig | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._sessions = session_factory
        self._knowledge_base = knowledge_base
        self._model = model
        self._lease = lease
        self._containment = containment
        self._policy = policy or PolicyConfig()
        self._clock = clock
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        for number in range(WORKERS):
            thread = threading.Thread(target=self._run, name=f"analysis-{number}", daemon=True)
            thread.start()
            self._threads.append(thread)

    def stop(self, timeout: float = 5) -> None:
        """Detiene los hilos; un análisis interrumpido se retoma en el siguiente arranque."""
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout)

    def process_next(self) -> bool:
        """Procesa una alerta de la cola; devuelve False si no había ninguna pendiente."""
        with self._sessions() as session, session.begin():
            claim = queue.claim_next(session, self._clock(), self._lease)
        if claim is None:
            return False
        try:
            # Solo se supera el máximo si el proceso se interrumpió en todos los intentos.
            if claim.attempt > queue.MAX_ATTEMPTS:
                raise AnalysisFailed("El análisis se interrumpió repetidamente", retryable=False)
            self._analyze(claim)
        except InvalidAlertTransition:
            log.info("La alerta %s ya tenía una decisión", claim.alert_id)
            with self._sessions() as session, session.begin():
                queue.finish(session, claim.alert_id)
        except AnalysisFailed as error:
            self._register_failure(claim, str(error), error.retryable)
        except Exception as error:
            log.exception("Error inesperado al analizar la alerta %s", claim.alert_id)
            self._register_failure(claim, f"Error interno ({type(error).__name__})", True)
        return True

    def _analyze(self, claim: Claim) -> None:
        # Se comprueba antes de analizar: así ninguna decisión autónoma queda registrada
        # sin medios para ejecutarla.
        try:
            signer, executor = self._containment()
        except (ValueError, OSError) as error:
            log.error("Configuración de contención no válida: %s", error)
            raise AnalysisFailed("La contención no está disponible") from error

        with self._sessions() as session:
            with session.begin():
                alert = load_alert(session, claim.alert_id)
            record = self._agent(session).analyze(alert)
            if record.status is AnalysisStatus.COMPLETED:
                queue.finish(session, claim.alert_id)
            # La decisión se confirma antes de actuar: una interrupción durante la
            # contención no puede provocar que se ejecute dos veces.
            session.commit()
            if record.status is not AnalysisStatus.COMPLETED:
                raise AnalysisFailed(
                    "; ".join(record.errors), retryable=record.status is AnalysisStatus.FAILED
                )
            if record.decision_type is DecisionType.AUTONOMOUS:
                self._contain(session, claim, signer, executor)

    def _agent(self, session: Session) -> AlertAgent:
        return AlertAgent(
            AgentDependencies(
                retriever=(
                    KnowledgeBaseRetriever(self._knowledge_base)
                    if self._knowledge_base is not None
                    else UnavailableRetriever()
                ),
                model=self._model,
                policy=PostgreSQLPolicyEvaluator(session, config=self._policy, clock=self._clock),
                inventory=PerCallHostInventory(self._sessions),
                recorder=PostgreSQLAnalysisRecorder(session),
                clock=self._clock,
                history=PerCallAlertHistory(self._sessions),
            )
        )

    def _contain(
        self,
        session: Session,
        claim: Claim,
        signer: CommandSigner,
        executor: SignedCommandExecutor,
    ) -> None:
        """Firma y ejecuta la decisión; un fallo queda registrado en la propia acción."""
        try:
            with session.begin():
                decision_id = session.scalars(
                    select(PolicyDecision.decision_id)
                    .where(PolicyDecision.alert_id == claim.alert_id)
                    .order_by(desc(PolicyDecision.decision_id))
                    .limit(1)
                ).one()
                _, command = create_signed_action(session, decision_id, signer)
                try:
                    execute_persisted_action(session, command, executor)
                except ActionExecutionError:
                    # No se propaga para que se confirmen el estado failed y su auditoría.
                    log.exception("Falló la contención de la alerta %s", claim.alert_id)
        except Exception:
            # La alerta ya tiene una decisión: repetir el análisis no resolvería el fallo.
            log.exception("No se pudo registrar la contención de la alerta %s", claim.alert_id)

    def _register_failure(self, claim: Claim, reason: str, retryable: bool) -> None:
        with self._sessions() as session, session.begin():
            if retryable and claim.attempt < queue.MAX_ATTEMPTS:
                queue.retry_later(session, claim, self._clock())
                return
            queue.finish(session, claim.alert_id)
            transition_alert(session, claim.alert_id, "analysis_failed", reason)
            session.add(
                AuditEvent(
                    event_type="analysis_failed",
                    entity_type="alert",
                    entity_id=str(claim.alert_id),
                )
            )
        log.error("Análisis de la alerta %s abandonado: %s", claim.alert_id, reason)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                if not self.process_next():
                    self._stop.wait(IDLE_WAIT_S)
            except Exception:
                # Sin base de datos no hay cola que consultar; el trabajo se conserva en ella.
                log.exception("No se pudo consultar la cola de análisis")
                self._stop.wait(ERROR_WAIT_S)
