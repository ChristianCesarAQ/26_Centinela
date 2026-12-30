"""Pruebas del recorrido de una alerta: recepción, cola, análisis y contención."""

import json
import os
import unittest
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from app import main
from app.alerts import queue
from app.alerts.processor import AlertProcessor
from app.api import ingest, routes
from app.api.sensor_server import sensor_app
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
from tests.containment_lab import ContainmentLab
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
        self.client = TestClient(main.app)
        self.sensor = TestClient(sensor_app, headers={"X-Sensor-Key": SENSOR_KEY})

    def _post(self, **overrides):
        alert = self._alert(**{"source_ip": SOURCE, "target_ip": TARGET, **overrides})
        return self.sensor.post("/alerts", content=alert.model_dump_json())

    def _processor(self, model=None, kb=EMPTY_KB, lab=None, **overrides):
        self.opened = []

        def session_factory():
            self.opened.append(self.new_session())
            return self.opened[-1]

        options = {
            "knowledge_base": kb,
            "model": model,
            "lease": LEASE,
            "containment": lambda: (lab or ContainmentLab()).gateway,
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

    def test_every_origin_and_target_is_stored_with_its_priority(self):
        self._register_host("172.31.5.9", "infraestructura", protected=True)
        cases = (
            (SOURCE, TARGET, "registered", "normal"),
            (SOURCE, "172.31.5.9", "registered", "high"),
            (SOURCE, "198.51.100.7", "registered", "normal"),
            ("172.31.5.9", TARGET, "protected", "critical"),
            ("172.31.5.77", TARGET, "unregistered", "high"),
            ("203.0.113.25", TARGET, "external", "normal"),
        )
        for source_ip, target_ip, kind, priority in cases:
            with self.subTest(source_ip=source_ip, target_ip=target_ip):
                response = self._post(source_ip=source_ip, target_ip=target_ip)
                self.assertEqual(response.status_code, 202)
                stored = self.session.get(Alert, UUID(response.json()["alert_id"]))
                self.assertEqual((stored.origin_kind, stored.priority), (kind, priority))
        self.assertEqual(self._count(AnalysisJob), len(cases))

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

    def test_containment_targets_the_source(self):
        self._post()
        self._processor(ScriptedModel(VALID_ANSWER)).process_next()
        self.assertIn(f"target_ip={SOURCE}", self._actions()[0].result)

    def test_later_alerts_of_a_contained_origin_are_only_logged(self):
        self._register_host("172.31.5.2", "otro-cliente")
        self._post()
        self._post(target_ip="172.31.5.2")
        processor = self._processor(ScriptedModel(VALID_ANSWER, VALID_ANSWER))
        processor.process_next()
        processor.process_next()
        self.session.expire_all()
        statuses = self.session.scalars(
            select(Alert.status).where(Alert.sensor_id == self.sensor_pk)
        ).all()
        self.assertCountEqual(statuses, ["contained", "logged"])
        self.assertEqual(len(self._actions()), 1)

    def test_failed_containment_keeps_the_decision_and_is_not_analyzed_again(self):
        self._post()
        processor = self._processor(ScriptedModel(VALID_ANSWER), lab=ContainmentLab(failing=True))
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
        unavailable = mock.Mock(side_effect=FileNotFoundError("containment-private-key.pem"))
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


class OperatorTestCase(AlertFlowTestCase):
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

    def _post_action(self, alert_id, action):
        return self.client.post(f"/alerts/{alert_id}/{action}", json={})

    @contextmanager
    def _containment(self, lab=None):
        """Atiende las rutas con el servicio indicado; por defecto, uno que funciona."""
        gateway = (lab or ContainmentLab()).gateway
        with mock.patch.object(routes, "gateway_from_env", return_value=gateway):
            yield


class ManualRetryTests(OperatorTestCase):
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


class ContainmentRetryTests(OperatorTestCase):
    def _approved_alert(self):
        """Alerta aprobada cuya contención falló."""
        alert_id = self._post().json()["alert_id"]
        self._processor(
            ScriptedModel(VALID_ANSWER), lab=ContainmentLab(failing=True)
        ).process_next()
        self.assertEqual(self._status(), "approved")
        return alert_id

    def test_failed_containment_can_be_repeated(self):
        alert_id = self._approved_alert()
        with self._containment(ContainmentLab(failing=True)):
            self.assertEqual(self._post_action(alert_id, "contain").status_code, 503)
        self.assertEqual(self._status(), "approved")
        with self._containment():
            self.assertEqual(self._post_action(alert_id, "contain").status_code, 200)
            self.assertEqual(self._post_action(alert_id, "contain").status_code, 409)
        self.assertEqual(self._status(), "contained")
        self.assertCountEqual(
            [action.status for action in self._actions()], ["failed", "failed", "executed"]
        )

    def test_approval_interrupted_before_containment_can_be_completed(self):
        alert_id = self._post().json()["alert_id"]
        self._processor(model=None).process_next()
        with (
            self._containment(),
            mock.patch.object(routes, "contain", side_effect=RuntimeError("interrumpido")),
            self.assertRaises(RuntimeError),
        ):
            self._post_action(alert_id, "approve")
        self.assertEqual(self._status(), "approved")
        with self._containment():
            self.assertEqual(self._post_action(alert_id, "contain").status_code, 200)
        self.assertEqual(self._status(), "contained")

    def test_nothing_is_approved_without_the_signing_key(self):
        alert_id = self._post().json()["alert_id"]
        self._processor(model=None).process_next()
        with mock.patch.object(routes, "gateway_from_env", side_effect=FileNotFoundError):
            self.assertEqual(self._post_action(alert_id, "approve").status_code, 503)
        self.assertEqual(self._status(), "pending_approval")

    def test_failed_containment_can_be_discarded(self):
        alert_id = self._approved_alert()
        self.assertEqual(self._post_action(alert_id, "reject").status_code, 200)
        self.assertEqual(self._status(), "rejected")
        with self._containment():
            self.assertEqual(self._post_action(alert_id, "contain").status_code, 409)

    def test_order_in_progress_cannot_be_discarded(self):
        alert_id = self._post().json()["alert_id"]
        self._processor(
            ScriptedModel(VALID_ANSWER), lab=ContainmentLab(outage="mute")
        ).process_next()
        self.assertEqual([action.status for action in self._actions()], ["pending"])
        self.assertEqual(self._post_action(alert_id, "reject").status_code, 409)
        self.assertEqual(self._status(), "approved")

    def test_pending_alert_cannot_skip_the_review(self):
        alert_id = self._post().json()["alert_id"]
        self._processor(model=None).process_next()
        with self._containment():
            self.assertEqual(self._post_action(alert_id, "contain").status_code, 409)
        self.assertEqual(self._actions(), [])

    def test_contained_origin_is_not_approved_twice(self):
        self._register_host("172.31.5.2", "otro-cliente")
        first = self._post().json()["alert_id"]
        second = self._post(target_ip="172.31.5.2").json()["alert_id"]
        processor = self._processor(model=None)
        processor.process_next()
        processor.process_next()
        with self._containment():
            self.assertEqual(self._post_action(first, "approve").status_code, 200)
            self.assertEqual(self._post_action(second, "approve").status_code, 409)
        self.assertEqual(self.session.get(Alert, UUID(second)).status, "pending_approval")

    def test_origin_with_two_failed_containments_is_isolated_once(self):
        self._register_host("172.31.5.2", "otro-cliente")
        first = self._post().json()["alert_id"]
        second = self._post(target_ip="172.31.5.2").json()["alert_id"]
        model = ScriptedModel(VALID_ANSWER, VALID_ANSWER)
        processor = self._processor(model, lab=ContainmentLab(failing=True))
        processor.process_next()
        processor.process_next()
        self.assertEqual(self.session.get(Alert, UUID(second)).status, "approved")
        with self._containment():
            self.assertEqual(self._post_action(first, "contain").status_code, 200)
            self.assertEqual(self._post_action(second, "contain").status_code, 409)
        self.assertEqual([a.status for a in self._actions()].count("executed"), 1)

    def test_analyst_cannot_repeat_a_containment(self):
        alert_id = self._approved_alert()
        self._authenticate("analyst")
        with self._containment():
            self.assertEqual(self._post_action(alert_id, "contain").status_code, 403)
        self.assertEqual(self._status(), "approved")

    def test_host_removed_from_the_inventory_is_not_contained(self):
        alert_id = self._approved_alert()
        self.session.execute(
            update(Host).where(Host.ip_address == SOURCE).values(is_registered=False)
        )
        self.session.commit()
        with self._containment():
            self.assertEqual(self._post_action(alert_id, "contain").status_code, 409)
        self.assertEqual(self._status(), "approved")


class EscalationTests(OperatorTestCase):
    def _escalated_alert(self):
        self._register_host("172.31.5.9", "infraestructura", protected=True)
        alert_id = self._post(source_ip="172.31.5.9").json()["alert_id"]
        self._processor(ScriptedModel(VALID_ANSWER)).process_next()
        return alert_id

    def test_protected_origin_is_escalated_and_never_contained(self):
        alert_id = self._escalated_alert()
        self.assertEqual(self._status(), "escalated")
        self.assertIsNone(self._decision().target_host_id)
        with self._containment():
            self.assertEqual(self._post_action(alert_id, "approve").status_code, 409)
            self.assertEqual(self._post_action(alert_id, "contain").status_code, 409)
        self.assertEqual(self._actions(), [])

    def test_escalated_alert_is_closed_by_an_administrator(self):
        alert_id = self._escalated_alert()
        self._authenticate("analyst")
        self.assertEqual(self._post_action(alert_id, "resolve").status_code, 403)
        self._authenticate("admin")
        self.assertEqual(self._post_action(alert_id, "resolve").status_code, 200)
        self.assertEqual(self._status(), "resolved")
        self.assertEqual(self._post_action(alert_id, "resolve").status_code, 409)

    def test_critical_alerts_lead_the_list_until_they_are_attended(self):
        critical = self._escalated_alert()
        later = {
            "window_start": FUTURE,
            "observed_at": FUTURE + timedelta(seconds=5),
            "window_end": FUTURE + timedelta(seconds=10),
        }
        recent = self._post(**later).json()["alert_id"]

        def listed():
            items = self.client.get("/alerts").json()["items"]
            return [item["alert_id"] for item in items][:2]

        self.assertEqual(listed(), [critical, recent])
        self._post_action(critical, "resolve")
        self.assertEqual(listed(), [recent, critical])

    def test_addresses_outside_the_inventory_are_not_listed_as_hosts(self):
        self._post(source_ip="203.0.113.25", target_ip="198.51.100.7")
        alert = self.client.get("/alerts").json()["items"][0]
        self.assertEqual(alert["target_ip"], "198.51.100.7")
        self.assertEqual(alert["origin_kind"], "external")
        hosts = self.client.get("/hosts").json()["items"]
        self.assertNotIn("198.51.100.7", [host["ip_address"] for host in hosts])

    def test_failed_connections_are_shown_when_the_sensor_measures_them(self):
        base = self._alert(source_ip=SOURCE, target_ip=TARGET).features.model_dump()
        cases = ((SOURCE, 97, {"failed_connections": 97}), (TARGET, None, {}))
        for source_ip, value, expected in cases:
            features = base | {"failed_connections": value}
            alert_id = self._post(source_ip=source_ip, features=features).json()["alert_id"]
            features = self.client.get(f"/alerts/{alert_id}").json()["features"]
            shown = {k: v for k, v in features.items() if k == "failed_connections"}
            self.assertEqual(shown, expected)
            self.assertIn("syn_count", features)

    def test_usual_values_reach_the_detail_when_the_sensor_sends_them(self):
        usual = {"dst_ports_distinct": 4, "dst_ips_distinct": 14, "failed_connections": 0}
        for source_ip, value in ((SOURCE, usual), (TARGET, None)):
            alert_id = self._post(source_ip=source_ip, usual_max=value).json()["alert_id"]
            detail = self.client.get(f"/alerts/{alert_id}").json()
            self.assertEqual(detail["usual_max"], value)

    def test_host_counts_its_open_alerts_as_origin_or_target(self):
        self._post()
        self._processor(model=None).process_next()
        hosts = self.client.get("/hosts", params={"page_size": 100}).json()["items"]
        active = {host["ip_address"]: host["active_alerts"] for host in hosts}
        self.assertEqual((active[SOURCE], active[TARGET]), (1, 1))

    def test_containment_tells_whether_the_host_is_really_isolated(self):
        self._register_host("172.31.5.2", "otro-cliente")
        expected = {SOURCE: True, "172.31.5.2": False, TARGET: None}
        for source, lab in (
            (SOURCE, ContainmentLab(simulate=True)),
            ("172.31.5.2", ContainmentLab()),
        ):
            alert_id = self._post(source_ip=source).json()["alert_id"]
            self._processor(ScriptedModel(VALID_ANSWER), lab=lab).process_next()
            action = self.client.get(f"/alerts/{alert_id}").json()["actions"][0]
            self.assertIs(action["simulated"], expected[source])
        hosts = self.client.get("/hosts", params={"page_size": 100}).json()["items"]
        listed = {host["ip_address"]: host["containment_simulated"] for host in hosts}
        for address, simulated in expected.items():
            self.assertIs(listed[address], simulated)
        failed = self._post(source_ip=TARGET, target_ip=SOURCE).json()["alert_id"]
        self._processor(
            ScriptedModel(VALID_ANSWER), lab=ContainmentLab(failing=True)
        ).process_next()
        action = self.client.get(f"/alerts/{failed}").json()["actions"][0]
        self.assertIsNone(action["simulated"])

    def test_containment_mode_is_the_one_reported_by_the_service(self):
        for simulated in (True, False):
            with self._containment(ContainmentLab(simulate=simulated)):
                self.assertEqual(self.client.get("/containment").json(), {"simulated": simulated})
        with self._containment(ContainmentLab(outage="down")):
            self.assertEqual(self.client.get("/containment").status_code, 503)


class PerimeterTests(OperatorTestCase):
    OUTSIDER = "203.0.113.25"

    def _pending(self, **overrides):
        alert_id = self._post(source_ip=self.OUTSIDER, **overrides).json()["alert_id"]
        self._processor(ScriptedModel(VALID_ANSWER)).process_next()
        return alert_id

    def test_external_origin_is_blocked_only_after_approval(self):
        lab = ContainmentLab()
        alert_id = self._pending()
        self.assertEqual(self._status(), "pending_approval")
        self.assertEqual(lab.orders, 0)
        with self._containment(lab):
            response = self._post_action(alert_id, "approve")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(lab.perimeter.isolated, {f"contenedor-{self.OUTSIDER}"})
            self.assertEqual(lab.network.isolated, set())
            action = self.client.get(f"/actions/{response.json()['action_id']}").json()
            self.assertEqual((action["action_type"], action["simulated"]), ("block_ip", False))
            released = self.client.post(f"/actions/{action['action_id']}/release")
        self.assertEqual(released.status_code, 200)
        self.assertEqual(lab.perimeter.isolated, set())
        self.assertEqual(self._status(), "reverted")

    def test_blocked_address_is_not_blocked_twice(self):
        lab = ContainmentLab()
        first = self._pending()
        end = FUTURE + timedelta(minutes=1)
        window = {
            "window_start": end - timedelta(seconds=10),
            "observed_at": end - timedelta(seconds=5),
            "window_end": end,
        }
        self.now = end
        second = self._pending(**window)
        with self._containment(lab):
            self.assertEqual(self._post_action(first, "approve").status_code, 200)
            self.assertEqual(self._post_action(second, "approve").status_code, 409)
        self.assertEqual(lab.orders, 1)

    def test_address_registered_after_the_alert_is_not_blocked(self):
        alert_id = self._pending()
        self._register_host(self.OUTSIDER, "sede-remota")
        with self._containment():
            self.assertEqual(self._post_action(alert_id, "approve").status_code, 409)
        self.assertEqual(self._actions(), [])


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
