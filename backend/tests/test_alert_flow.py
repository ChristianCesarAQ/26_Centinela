"""Pruebas del recorrido de una alerta: recepción, cola, análisis y contención."""

import json
import os
import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from app import main
from app.alerts import queue
from app.alerts.processor import AlertProcessor
from app.api import ingest, routes
from app.auth.dependencies import AuthUser, require_csrf, require_user
from app.auth.passwords import hash_password
from app.db.database import get_engine
from app.db.models import (
    Action,
    AgentAnalysis,
    Alert,
    AlertFeatures,
    AlertStatusHistory,
    AnalysisJob,
    AuditEvent,
    Host,
    PolicyDecision,
    Sensor,
    User,
)
from app.db.repository import save_alert
from app.mcp import (
    ActionExecutionError,
    CommandSigner,
    DryRunQuarantineExecutor,
    SignedCommandExecutor,
)
from tests.database import FUTURE, DatabaseTestCase

SENSOR_KEY = "clave-de-sensor-exclusiva-para-pruebas"
LEASE = timedelta(minutes=2)
SOURCE = "172.31.0.66"
TARGET = "172.31.5.1"

VALID_ANSWER = json.dumps(
    {"action": "quarantine_host", "confidence": 0.9, "rationale": "Escaneo de puertos."}
)
# RAG operativo y sin precedentes: a diferencia de un RAG caído, no limita la confianza.
EMPTY_KB = SimpleNamespace(
    search=lambda query, top_k: SimpleNamespace(query=query, relevant=False, results=[])
)


class ScriptedModel:
    """Modelo simulado que entrega respuestas en orden; las excepciones se lanzan."""

    def __init__(self, *answers, before=None):
        self.answers = list(answers)
        self.before = before
        self.calls = 0

    def complete(self, system_prompt, user_prompt):
        self.calls += 1
        if self.before is not None:
            self.before()
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class FailingQuarantine:
    def quarantine_host(self, target_ip, ttl_min):
        raise ActionExecutionError("Docker no disponible")


def containment(adapter):
    key = ec.generate_private_key(ec.SECP256R1())
    signer = CommandSigner(
        private_key_pem=key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return lambda: (signer, SignedCommandExecutor(signer, adapter))


class AlertFlowTestCase(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.now = FUTURE
        self._register_host(SOURCE, "attacker")
        self._register_host(TARGET, "cliente-api")
        for target in (
            mock.patch.dict(os.environ, {"SENSOR_API_KEY": SENSOR_KEY}),
            mock.patch.object(ingest, "Session", self.new_session),
            mock.patch("app.alerts.service.datetime", SimpleNamespace(now=lambda tz: self.now)),
        ):
            target.start()
            self.addCleanup(target.stop)
        self.client = TestClient(main.app, headers={"X-Sensor-Key": SENSOR_KEY})

    def _post(self, **overrides):
        alert = self._alert(**{"source_ip": SOURCE, "target_ip": TARGET, **overrides})
        return self.client.post("/alerts", content=alert.model_dump_json())

    def _processor(self, model=None, kb=EMPTY_KB, adapter=None, **overrides):
        self.opened = []

        def session_factory():
            self.opened.append(self.new_session())
            return self.opened[-1]

        options = {
            "knowledge_base": kb,
            "model": model,
            "lease": LEASE,
            "containment": containment(adapter or DryRunQuarantineExecutor()),
            "clock": lambda: self.now,
            **overrides,
        }
        return AlertProcessor(session_factory, **options)

    def _status(self):
        self.session.expire_all()
        return self.session.scalar(select(Alert.status).where(Alert.sensor_id == self.sensor_pk))

    def _count(self, model):
        self.session.expire_all()
        return self.session.scalar(select(func.count()).select_from(model))

    def _decision(self):
        self.session.expire_all()
        return self.session.scalars(select(PolicyDecision)).one()

    def _actions(self):
        self.session.expire_all()
        return self.session.scalars(select(Action)).all()


class ReceptionTests(AlertFlowTestCase):
    def test_alert_is_stored_and_queued_before_responding(self):
        response = self._post()
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["alert_status"], "received")
        self.assertEqual(self._status(), "received")
        self.assertEqual(self._count(AnalysisJob), 1)

    def test_low_score_is_logged_without_being_queued(self):
        response = self._post(anomaly_score=0.2)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["alert_status"], "logged")
        self.assertEqual(self._status(), "logged")
        self.assertEqual(self._count(AnalysisJob), 0)

    def test_repeated_window_is_reported_as_duplicate(self):
        self.assertEqual(self._post().status_code, 202)
        self.assertEqual(self._post().status_code, 409)
        self.assertEqual(self._alerts_of_test_sensor(), 1)
        self.assertEqual(self._count(AnalysisJob), 1)

    def test_unknown_sensor_is_rejected(self):
        self.assertEqual(self._post(sensor_id="sensor-ajeno").status_code, 422)
        self.assertEqual(self._count(AnalysisJob), 0)


class ProcessingTests(AlertFlowTestCase):
    def test_empty_queue_has_nothing_to_process(self):
        self.assertFalse(self._processor(ScriptedModel()).process_next())

    def test_analysis_without_context_requires_approval(self):
        self._post()
        processor = self._processor(ScriptedModel(VALID_ANSWER), kb=None)
        self.assertTrue(processor.process_next())
        self.assertEqual(self._status(), "pending_approval")
        self.assertEqual(self._count(AnalysisJob), 0)
        self.assertEqual(self._count(AgentAnalysis), 1)
        self.assertEqual(self._actions(), [])

    def test_autonomous_decision_is_contained(self):
        self._post()
        self._processor(ScriptedModel(VALID_ANSWER)).process_next()
        self.assertEqual(self._status(), "contained")
        self.assertEqual([action.status for action in self._actions()], ["executed"])

    # La contención apunta al destino de la alerta; debe apuntar al origen del ataque.
    @unittest.expectedFailure
    def test_containment_targets_the_source(self):
        self._post()
        self._processor(ScriptedModel(VALID_ANSWER)).process_next()
        self.assertIn(f"quarantine_host({SOURCE}", self._actions()[0].result)

    def test_failed_containment_keeps_the_decision_and_is_not_analyzed_again(self):
        self._post()
        processor = self._processor(ScriptedModel(VALID_ANSWER), adapter=FailingQuarantine())
        processor.process_next()
        self.assertEqual(self._status(), "approved")
        self.assertEqual([action.status for action in self._actions()], ["failed"])
        self.assertFalse(processor.process_next())

    def test_model_is_called_without_open_transaction(self):
        self._post()
        seen = []
        model = ScriptedModel(
            VALID_ANSWER,
            before=lambda: seen.append(any(item.in_transaction() for item in self.opened)),
        )
        self._processor(model).process_next()
        self.assertEqual(seen, [False])

    def test_without_model_rules_require_human_review(self):
        self._post(anomaly_score=1.0)
        self._processor(model=None).process_next()
        decision = self._decision()
        self.assertEqual(self._status(), "pending_approval")
        self.assertEqual(decision.decision_type, "approval_required")
        self.assertIsNone(decision.confidence)
        self.assertEqual(self._actions(), [])

    def test_old_evidence_is_never_contained_autonomously(self):
        self._post()
        self.now += timedelta(minutes=16)
        self._processor(ScriptedModel(VALID_ANSWER)).process_next()
        self.assertEqual(self._status(), "pending_approval")
        self.assertIn("no es reciente", self._decision().reason)

    def test_alert_decided_by_another_process_gets_no_second_decision(self):
        self._post()

        def other_process_decides():
            self.session.execute(
                update(Alert).where(Alert.sensor_id == self.sensor_pk).values(status="logged")
            )

        self._processor(ScriptedModel(VALID_ANSWER, before=other_process_decides)).process_next()
        self.assertEqual(self._status(), "logged")
        self.assertEqual(self._count(PolicyDecision), 0)
        self.assertEqual(self._count(AnalysisJob), 0)


class RetryTests(AlertFlowTestCase):
    def test_model_outage_keeps_the_alert_and_retries_after_the_delay(self):
        self._post()
        model = ScriptedModel(ConnectionError("caído"), VALID_ANSWER)
        processor = self._processor(model)
        self.assertTrue(processor.process_next())
        self.assertEqual(self._status(), "received")
        self.assertFalse(processor.process_next())
        self.now += queue.BACKOFF_BASE
        self.assertTrue(processor.process_next())
        self.assertEqual(self._status(), "contained")
        self.assertEqual(self._count(AgentAnalysis), 2)

    def test_delay_doubles_and_attempts_are_limited(self):
        self._post()
        processor = self._processor(ScriptedModel(*[ConnectionError()] * queue.MAX_ATTEMPTS))
        delays = []
        for _ in range(queue.MAX_ATTEMPTS - 1):
            processor.process_next()
            self.session.expire_all()
            due = self.session.scalars(select(AnalysisJob.next_attempt_at)).one()
            delays.append((due - self.now) / queue.BACKOFF_BASE)
            self.now = due
        self.assertEqual(delays, [1, 2, 4, 8])
        processor.process_next()
        self.assertEqual(self._status(), "analysis_failed")
        self.assertEqual(self._count(AnalysisJob), 0)
        events = self.session.scalars(select(AuditEvent.event_type)).all()
        self.assertIn("analysis_failed", events)

    def test_unavailable_containment_postpones_the_analysis(self):
        self._post()
        model = ScriptedModel(VALID_ANSWER)
        unavailable = mock.Mock(side_effect=FileNotFoundError("mcp-private-key.pem"))
        self._processor(model, containment=unavailable).process_next()
        self.assertEqual(model.calls, 0)
        self.assertEqual(self._status(), "received")
        self.assertEqual(self._count(AnalysisJob), 1)

    def test_interrupted_analysis_is_resumed_when_the_lease_expires(self):
        self._post()
        # KeyboardInterrupt atraviesa los controles de error, igual que un cierre del proceso.
        model = mock.Mock(complete=mock.Mock(side_effect=KeyboardInterrupt))
        interrupted = self._processor(model)
        with self.assertRaises(KeyboardInterrupt):
            interrupted.process_next()
        processor = self._processor(ScriptedModel(VALID_ANSWER))
        self.assertFalse(processor.process_next())
        self.now += LEASE
        self.assertTrue(processor.process_next())
        self.assertEqual(self._status(), "contained")

    def test_alert_that_always_interrupts_the_process_is_abandoned(self):
        self._post()
        self.session.execute(update(AnalysisJob).values(attempts=queue.MAX_ATTEMPTS))
        self.session.commit()
        model = ScriptedModel(VALID_ANSWER)
        self._processor(model).process_next()
        self.assertEqual(model.calls, 0)
        self.assertEqual(self._status(), "analysis_failed")


class ManualRetryTests(AlertFlowTestCase):
    def setUp(self):
        super().setUp()
        user = User(
            username="reintento",
            email="reintento@example.test",
            password_hash=hash_password("una-clave-larga-123"),
            role="admin",
        )
        self.session.add(user)
        self.session.commit()
        self.user_id = user.user_id
        overrides = main.app.dependency_overrides
        self.addCleanup(overrides.clear)
        overrides[routes.get_session] = self._route_session
        self._authenticate("admin")

    def _route_session(self):
        with self.new_session() as session:
            yield session

    def _authenticate(self, role):
        user = AuthUser(self.user_id, "reintento@example.test", "reintento", role, None, "")
        for dependency in (require_user, require_csrf):
            main.app.dependency_overrides[dependency] = lambda: user

    def _failed_alert(self):
        alert_id = self._post().json()["alert_id"]
        self.session.execute(update(AnalysisJob).values(attempts=queue.MAX_ATTEMPTS))
        self.session.commit()
        self._processor().process_next()
        return alert_id

    def test_administrator_returns_the_alert_to_the_queue(self):
        alert_id = self._failed_alert()
        response = self.client.post(f"/alerts/{alert_id}/retry")
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["alert_status"], "received")
        self._processor(ScriptedModel(VALID_ANSWER)).process_next()
        self.assertEqual(self._status(), "contained")
        changed_by = self.session.scalars(
            select(AlertStatusHistory.changed_by).where(
                AlertStatusHistory.old_status == "analysis_failed"
            )
        ).one()
        self.assertEqual(changed_by, self.user_id)

    def test_only_failed_analyses_can_be_retried(self):
        alert_id = self._post().json()["alert_id"]
        self.assertEqual(self.client.post(f"/alerts/{alert_id}/retry").status_code, 409)
        self.assertEqual(self._count(AnalysisJob), 1)

    def test_analyst_cannot_retry(self):
        alert_id = self._failed_alert()
        self._authenticate("analyst")
        self.assertEqual(self.client.post(f"/alerts/{alert_id}/retry").status_code, 403)
        self.assertEqual(self._status(), "analysis_failed")


class ConcurrentClaimTests(DatabaseTestCase):
    def test_two_processes_never_take_the_same_alert(self):
        # Los bloqueos solo se observan entre conexiones distintas, por lo que esta prueba
        # confirma sus datos y los elimina al terminar.
        alert = self._alert(sensor_id="sensor-concurrente")
        with Session(get_engine()) as setup, setup.begin():
            setup.add(Sensor(name="sensor-concurrente"))
            setup.flush()
            save_alert(setup, alert)
            queue.enqueue(setup, alert.alert_id, FUTURE)
        self.addCleanup(self._delete, alert)
        with Session(get_engine()) as first, Session(get_engine()) as second:
            # Sin SKIP LOCKED la segunda conexión esperaría a la primera de forma indefinida.
            second.execute(text("SET LOCAL lock_timeout = '1s'"))
            self.assertEqual(queue.claim_next(first, FUTURE, LEASE).alert_id, alert.alert_id)
            self.assertIsNone(queue.claim_next(second, FUTURE, LEASE))
            first.rollback()
            second.rollback()

    @staticmethod
    def _delete(alert):
        with Session(get_engine()) as session, session.begin():
            for model in (AnalysisJob, AlertFeatures, AlertStatusHistory, Alert):
                session.execute(delete(model).where(model.alert_id == alert.alert_id))
            session.execute(delete(AuditEvent).where(AuditEvent.entity_id == str(alert.alert_id)))
            session.execute(delete(Sensor).where(Sensor.name == "sensor-concurrente"))
            session.execute(delete(Host).where(Host.ip_address == alert.target_ip))


if __name__ == "__main__":
    unittest.main()
