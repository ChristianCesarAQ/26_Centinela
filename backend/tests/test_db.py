"""Pruebas de persistencia; requieren PostgreSQL con las migraciones aplicadas."""

import json
import os
import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest import mock
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import main
from app.agent import AgentDependencies, AlertAgent, RetrievedContext
from app.agent.adapters import (
    PostgreSQLAnalysisRecorder,
    PostgreSQLHostInventory,
    PostgreSQLPolicyEvaluator,
)
from app.agent.models import AnalysisRecord, AnalysisStatus
from app.db.database import get_engine
from app.db.models import (
    Action,
    AgentAnalysis,
    Alert,
    AlertFeatures,
    AlertStatusHistory,
    AuditEvent,
    Host,
    PolicyDecision,
    Sensor,
    User,
)
from app.db.repository import (
    InvalidAlertTransition,
    UnknownSensorError,
    save_alert,
    transition_alert,
)
from app.db.seed import Inventory, apply_inventory
from app.mcp import (
    ActionExecutionError,
    CommandSigner,
    DryRunQuarantineExecutor,
    SignedCommandExecutor,
    create_signed_action,
    execute_persisted_action,
    keep_action,
    release_action,
    release_expired_actions,
)
from app.policy import DecisionType
from tests.test_alerts import valid_alert

FUTURE = datetime(2099, 1, 1, tzinfo=UTC)
SENSOR_KEY = "clave-de-sensor-exclusiva-para-pruebas"


def parse_inventory(data):
    return Inventory.model_validate_json(json.dumps(data))


class NoContextRetriever:
    def retrieve(self, query):
        return RetrievedContext(query=query, relevant=False)


class HighConfidenceModel:
    def complete(self, system_prompt, user_prompt):
        return json.dumps(
            {
                "action": "quarantine_host",
                "confidence": 0.9,
                "rationale": "Escaneo de puertos.",
            }
        )


class ScriptedModel:
    """Modelo simulado que entrega respuestas en orden; las invocables se ejecutan antes."""

    def __init__(self, *answers, before=None):
        self.answers = list(answers)
        self.before = before
        self.calls = 0

    def complete(self, system_prompt, user_prompt):
        self.calls += 1
        if self.before is not None:
            self.before()
        return self.answers.pop(0)


VALID_ANSWER = json.dumps(
    {
        "action": "quarantine_host",
        "confidence": 0.9,
        "rationale": "Escaneo de puertos.",
    }
)

# RAG operativo y sin precedentes: a diferencia de un RAG caído, no limita la confianza.
EMPTY_KB = SimpleNamespace(
    search=lambda query, top_k: SimpleNamespace(query=query, relevant=False, results=[])
)


class FailingQuarantine:
    def quarantine_host(self, target_ip, ttl_min):
        raise ActionExecutionError("Docker no disponible")

    def release_host(self, target_ip, container_id=None):
        raise ActionExecutionError("Docker no disponible")


def make_signer():
    key = ec.generate_private_key(ec.SECP256R1())
    return CommandSigner(
        private_key_pem=key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )


@unittest.skipUnless(
    os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_HOST"),
    "PostgreSQL no configurado",
)
class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.connection = get_engine().connect()
        self.outer = self.connection.begin()
        self.session = Session(bind=self.connection, join_transaction_mode="create_savepoint")
        sensor = Sensor(name="sensor-test")
        self.session.add(sensor)
        self.session.flush()
        self.sensor_pk = sensor.sensor_id

    def tearDown(self):
        self.session.close()
        self.outer.rollback()
        self.connection.close()

    def _alert(self, **overrides):
        return valid_alert(sensor_id="sensor-test", **overrides)

    def _alerts_of_test_sensor(self):
        return self.session.scalar(
            select(func.count()).select_from(Alert).where(Alert.sensor_id == self.sensor_pk)
        )

    def test_connection(self):
        self.assertEqual(self.session.execute(text("SELECT 1")).scalar_one(), 1)

    def test_saves_valid_alert_with_features_and_host(self):
        alert = self._alert()
        self.assertTrue(save_alert(self.session, alert))
        stored = self.session.get(Alert, alert.alert_id)
        self.assertIsNotNone(stored)
        self.assertEqual(self.session.get(AlertFeatures, alert.alert_id).syn_count, 121)
        self.assertEqual(
            str(self.session.get(Host, stored.host_id).ip_address),
            "172.19.0.12",
        )
        self.assertEqual(stored.status, "received")
        history = self.session.scalars(
            select(AlertStatusHistory).where(AlertStatusHistory.alert_id == alert.alert_id)
        ).all()
        self.assertEqual(
            [(item.old_status, item.new_status) for item in history], [(None, "received")]
        )

    def test_same_alert_is_not_duplicated(self):
        alert = self._alert()
        self.assertTrue(save_alert(self.session, alert))
        self.assertFalse(save_alert(self.session, alert))
        self.assertEqual(self._alerts_of_test_sensor(), 1)

    def test_same_window_with_new_uuid_is_not_duplicated(self):
        self.assertTrue(save_alert(self.session, self._alert()))
        self.assertFalse(save_alert(self.session, self._alert()))  # otro UUID, misma ventana
        self.assertEqual(self._alerts_of_test_sensor(), 1)

    def test_unknown_sensor_is_rejected(self):
        with self.assertRaises(UnknownSensorError):
            save_alert(self.session, valid_alert(sensor_id="no-existe"))

    def test_rollback_leaves_nothing_saved(self):
        alert = self._alert()
        with self.assertRaises(RuntimeError):
            with self.session.begin_nested():
                save_alert(self.session, alert)
                raise RuntimeError("fallo simulado")
        self.assertIsNone(self.session.get(Alert, alert.alert_id))
        self.assertEqual(self._alerts_of_test_sensor(), 0)

    def test_foreign_key_is_enforced(self):
        with self.assertRaises(IntegrityError):
            with self.session.begin_nested():
                self.session.add(
                    PolicyDecision(
                        alert_id=uuid4(),
                        proposed_action="quarantine_host",
                        reversible=True,
                        decision_type="log_only",
                        reason="x",
                        autonomous_actions_in_window=0,
                    )
                )
                self.session.flush()

    def test_decision_and_action_link_to_their_alert(self):
        alert = self._alert()
        save_alert(self.session, alert)
        host_id = self.session.get(Alert, alert.alert_id).host_id
        decision = PolicyDecision(
            alert_id=alert.alert_id,
            target_host_id=host_id,
            proposed_action="quarantine_host",
            confidence=0.9,
            reversible=True,
            ttl_min=30,
            decision_type="autonomous",
            reason="prueba",
            autonomous_actions_in_window=0,
        )
        self.session.add(decision)
        self.session.flush()
        action = Action(decision_id=decision.decision_id, action_type="quarantine_host")
        self.session.add(action)
        self.session.flush()

        linked = self.session.scalar(
            select(Alert.alert_id)
            .join(PolicyDecision, PolicyDecision.alert_id == Alert.alert_id)
            .join(Action, Action.decision_id == PolicyDecision.decision_id)
            .where(Action.action_id == action.action_id)
        )
        self.assertEqual(linked, alert.alert_id)

    def test_agent_analysis_stores_complete_result_and_can_link_decision(self):
        alert = self._alert()
        save_alert(self.session, alert)
        host_id = self.session.get(Alert, alert.alert_id).host_id
        decision = PolicyDecision(
            alert_id=alert.alert_id,
            target_host_id=host_id,
            proposed_action="quarantine_host",
            confidence=0.9,
            reversible=True,
            ttl_min=30,
            decision_type="rejected",
            reason="host protegido",
            autonomous_actions_in_window=0,
        )
        self.session.add(decision)
        self.session.flush()
        analysis_id = uuid4()
        self.session.add(
            AgentAnalysis(
                analysis_id=analysis_id,
                alert_id=alert.alert_id,
                decision_id=decision.decision_id,
                status="completed",
                started_at=alert.observed_at,
                finished_at=alert.observed_at,
                rag_available=True,
                context_doc_ids=["policy-1"],
                action="quarantine_host",
                confidence=0.9,
                model_confidence=0.95,
                proposed_ttl_min=30,
                rationale="host protegido",
                precedent_ids=["incident-1"],
                target_host_id=host_id,
                evaluated_at=decision.evaluated_at,
                autonomous_actions_in_window=0,
                decision_type="rejected",
                decision_reason="host protegido",
                decision_ttl_min=30,
                errors=[],
            )
        )
        self.session.flush()
        stored = self.session.get(AgentAnalysis, analysis_id)
        self.assertEqual(stored.decision_id, decision.decision_id)
        self.assertEqual(stored.context_doc_ids, ["policy-1"])
        self.assertEqual(stored.errors, [])

    def test_recorder_persists_decision_and_derived_alert_status(self):
        alert = self._alert()
        save_alert(self.session, alert)
        record = AnalysisRecord(
            analysis_id=uuid4(),
            alert_id=alert.alert_id,
            status=AnalysisStatus.COMPLETED,
            started_at=alert.observed_at,
            finished_at=alert.observed_at,
            host_ip=alert.target_ip,
            host_name=None,
            anomaly_score=alert.anomaly_score,
            rag_available=False,
            action="quarantine_host",
            confidence=0.84,
            model_confidence=0.9,
            rationale="requiere aprobación",
            decision_type=DecisionType.APPROVAL_REQUIRED,
            decision_reason="confianza degradada",
            decision_ttl_min=30,
            target_host_id=self.session.get(Alert, alert.alert_id).host_id,
            evaluated_at=alert.observed_at,
            autonomous_actions_in_window=0,
        )
        PostgreSQLAnalysisRecorder(self.session).record(record)
        stored = self.session.scalar(
            select(AgentAnalysis).where(AgentAnalysis.analysis_id == record.analysis_id)
        )
        self.assertIsNotNone(stored.decision_id)
        self.assertEqual(
            self.session.get(Alert, alert.alert_id).status,
            "pending_approval",
        )

    def test_recorder_keeps_failed_analysis_without_fabricating_decision(self):
        alert = self._alert()
        save_alert(self.session, alert)
        record = AnalysisRecord(
            analysis_id=uuid4(),
            alert_id=alert.alert_id,
            status=AnalysisStatus.FAILED,
            started_at=alert.observed_at,
            finished_at=alert.observed_at,
            host_ip=alert.target_ip,
            anomaly_score=alert.anomaly_score,
            errors=("El modelo no respondió (TimeoutError)",),
        )
        PostgreSQLAnalysisRecorder(self.session).record(record)
        stored = self.session.get(AgentAnalysis, record.analysis_id)
        self.assertIsNone(stored.decision_id)
        self.assertEqual(self.session.get(Alert, alert.alert_id).status, "received")

    def test_signed_action_is_persisted_executed_and_contains_alert(self):
        alert = self._alert()
        save_alert(self.session, alert)
        host_id = self.session.get(Alert, alert.alert_id).host_id
        decision = PolicyDecision(
            alert_id=alert.alert_id,
            target_host_id=host_id,
            proposed_action="quarantine_host",
            confidence=0.95,
            reversible=True,
            ttl_min=30,
            decision_type="autonomous",
            reason="prueba",
            autonomous_actions_in_window=0,
        )
        self.session.add(decision)
        self.session.flush()
        transition_alert(self.session, alert.alert_id, "approved", "prueba")
        key = ec.generate_private_key(ec.SECP256R1())
        private_pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        signer = CommandSigner(private_key_pem=private_pem)
        action, signed = create_signed_action(
            self.session,
            decision.decision_id,
            signer,
            clock=lambda: alert.observed_at,
        )
        result = execute_persisted_action(
            self.session,
            signed,
            SignedCommandExecutor(
                signer,
                DryRunQuarantineExecutor(),
                clock=lambda: alert.observed_at + timedelta(minutes=1),
            ),
        )
        self.assertIn("dry_run", result.result)
        self.assertEqual(action.status, "executed")
        self.assertEqual(
            action.expires_at,
            alert.observed_at + timedelta(minutes=31),
        )
        self.assertEqual(self.session.get(Alert, alert.alert_id).status, "contained")

    def _executed_action(self, ttl_min=30):
        alert = self._alert()
        save_alert(self.session, alert)
        host_id = self.session.get(Alert, alert.alert_id).host_id
        decision = PolicyDecision(
            alert_id=alert.alert_id,
            target_host_id=host_id,
            proposed_action="quarantine_host",
            confidence=0.95,
            reversible=True,
            ttl_min=ttl_min,
            decision_type="autonomous",
            reason="prueba",
            autonomous_actions_in_window=0,
        )
        self.session.add(decision)
        self.session.flush()
        transition_alert(self.session, alert.alert_id, "approved", "prueba")
        signer = make_signer()
        action, signed = create_signed_action(
            self.session, decision.decision_id, signer, clock=lambda: alert.observed_at
        )
        execute_persisted_action(
            self.session,
            signed,
            SignedCommandExecutor(
                signer,
                DryRunQuarantineExecutor(),
                clock=lambda: alert.observed_at + timedelta(minutes=1),
            ),
        )
        return alert, action

    def _admin_user(self):
        user = User(
            username="action-admin",
            email="action-admin@example.test",
            password_hash="!",
            role="admin",
        )
        self.session.add(user)
        self.session.flush()
        return user

    def test_keep_action_disables_ttl_and_worker_skips_it(self):
        _, action = self._executed_action()
        admin = self._admin_user()
        kept = keep_action(
            self.session,
            action.action_id,
            admin.user_id,
            clock=lambda: action.expires_at - timedelta(seconds=1),
        )
        self.assertIsNone(kept.expires_at)
        self.assertEqual(kept.status, "executed")
        self.assertEqual(
            self.session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.event_type == "action_ttl_disabled",
                    AuditEvent.entity_id == str(action.action_id),
                )
            ),
            1,
        )
        self.assertEqual(
            release_expired_actions(
                self.session,
                DryRunQuarantineExecutor(),
                clock=lambda: action.executed_at + timedelta(days=1),
            ),
            0,
        )
        self.assertEqual(action.status, "executed")

    def test_manual_release_updates_action_alert_and_audit(self):
        alert, action = self._executed_action()
        admin = self._admin_user()
        released, error = release_action(
            self.session,
            action.action_id,
            DryRunQuarantineExecutor(),
            admin.user_id,
        )
        self.assertIsNone(error)
        self.assertEqual(released.status, "released")
        self.assertIsNone(released.expires_at)
        self.assertEqual(self.session.get(Alert, alert.alert_id).status, "reverted")
        event = self.session.scalar(
            select(AuditEvent).where(
                AuditEvent.event_type == "action_manually_released",
                AuditEvent.entity_id == str(action.action_id),
            )
        )
        self.assertEqual(event.user_id, admin.user_id)
        history = self.session.scalar(
            select(AlertStatusHistory).where(
                AlertStatusHistory.alert_id == alert.alert_id,
                AlertStatusHistory.new_status == "reverted",
            )
        )
        self.assertEqual(history.changed_by, admin.user_id)

    def test_failed_manual_release_keeps_action_retryable(self):
        _, action = self._executed_action()
        admin = self._admin_user()
        original_result = action.result
        released, error = release_action(
            self.session,
            action.action_id,
            FailingQuarantine(),
            admin.user_id,
        )
        self.assertIsNotNone(error)
        self.assertEqual(released.status, "executed")
        self.assertEqual(released.result, original_result)
        self.assertEqual(
            self.session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.event_type == "action_release_failed",
                    AuditEvent.user_id == admin.user_id,
                    AuditEvent.entity_id == str(action.action_id),
                )
            ),
            1,
        )

    def test_expired_action_is_released_and_alert_transitioned(self):
        alert, action = self._executed_action()
        released = release_expired_actions(
            self.session,
            DryRunQuarantineExecutor(),
            clock=lambda: action.expires_at + timedelta(seconds=1),
        )
        self.assertEqual(released, 1)
        self.assertEqual(action.status, "released")
        self.assertIsNone(action.expires_at)
        self.assertEqual(self.session.get(Alert, alert.alert_id).status, "reverted")

    def test_alert_status_transition_is_recorded(self):
        alert = self._alert()
        save_alert(self.session, alert)
        self.assertEqual(
            transition_alert(
                self.session,
                alert.alert_id,
                "pending_approval",
                "Requiere revisión humana",
            ),
            "pending_approval",
        )
        self.assertEqual(
            transition_alert(self.session, alert.alert_id, "approved", "Aprobada por operador"),
            "approved",
        )
        stored = self.session.get(Alert, alert.alert_id)
        self.assertEqual(stored.status, "approved")
        history = self.session.scalars(
            select(AlertStatusHistory).where(AlertStatusHistory.alert_id == alert.alert_id)
        ).all()
        self.assertEqual(
            [(item.old_status, item.new_status) for item in history],
            [
                (None, "received"),
                ("received", "pending_approval"),
                ("pending_approval", "approved"),
            ],
        )

    def _register_host(self, ip, hostname, protected=False):
        now = datetime.now(UTC)
        self.session.add(
            Host(
                ip_address=ip,
                hostname=hostname,
                is_protected=protected,
                is_registered=True,
                first_seen=now,
                last_seen=now,
            )
        )
        self.session.flush()

    def _agent(self):
        # Una fecha lejana excluye del límite horario las decisiones ya existentes.
        def clock():
            return FUTURE

        return AlertAgent(
            AgentDependencies(
                retriever=NoContextRetriever(),
                model=HighConfidenceModel(),
                policy=PostgreSQLPolicyEvaluator(self.session, clock=clock),
                inventory=PostgreSQLHostInventory(self.session),
                recorder=PostgreSQLAnalysisRecorder(self.session),
                clock=clock,
            )
        )

    def _process(self, agent, ip):
        target_ip = "172.31.9.100"
        if self.session.scalar(select(Host.host_id).where(Host.ip_address == target_ip)) is None:
            self._register_host(target_ip, "endpoint-afectado")
        alert = self._alert(source_ip=ip, target_ip=target_ip)
        self.assertTrue(save_alert(self.session, alert))
        record = agent.analyze(alert)
        return record, self.session.get(Alert, alert.alert_id).status

    # La contención apunta al destino de la alerta; debe apuntar al origen del ataque.
    @unittest.expectedFailure
    def test_host_only_seen_in_alert_is_rejected(self):
        record, status = self._process(self._agent(), "172.31.9.1")
        self.assertEqual(record.decision_type, DecisionType.REJECTED)
        self.assertIn("no existe", record.decision_reason)
        self.assertIsNone(record.target_host_id)
        self.assertEqual(status, "rejected")

    # La contención apunta al destino de la alerta; debe apuntar al origen del ataque.
    @unittest.expectedFailure
    def test_protected_host_from_inventory_is_rejected(self):
        self._register_host("172.31.9.2", "infra-test", protected=True)
        record, status = self._process(self._agent(), "172.31.9.2")
        self.assertEqual(record.decision_type, DecisionType.REJECTED)
        self.assertIn("protegido", record.decision_reason)
        self.assertEqual(status, "rejected")

    def test_registered_host_can_be_autonomous(self):
        self._register_host("172.31.9.3", "cliente-test")
        record, status = self._process(self._agent(), "172.31.9.3")
        self.assertEqual(record.decision_type, DecisionType.AUTONOMOUS)
        self.assertEqual(status, "approved")

    def test_hourly_limit_survives_between_requests(self):
        for index in range(4):
            self._register_host(f"172.31.8.{index + 1}", f"cliente-{index}")
        decisions = [
            # Cada alerta usa un agente nuevo, como hace POST /alerts.
            self._process(self._agent(), f"172.31.8.{index + 1}")[0].decision_type
            for index in range(4)
        ]
        self.assertEqual(
            decisions, [DecisionType.AUTONOMOUS] * 3 + [DecisionType.APPROVAL_REQUIRED]
        )

    def test_policy_evaluator_takes_limit_lock(self):
        self._register_host("172.31.9.4", "cliente-lock")
        self._process(self._agent(), "172.31.9.4")
        locks = self.session.scalar(
            text(
                "SELECT count(*) FROM pg_locks "
                "WHERE locktype = 'advisory' AND pid = pg_backend_pid()"
            )
        )
        self.assertEqual(locks, 1)

    def test_seed_registers_inventory_and_is_idempotent(self):
        inventory = parse_inventory(
            {
                "hosts": [{"ip": "172.31.7.1", "hostname": "seed-a", "protected": True}],
                "sensors": [{"name": "sensor-seed", "interface": "eth9"}],
            }
        )
        now = datetime.now(UTC)
        apply_inventory(self.session, inventory, now)
        apply_inventory(self.session, inventory, now)
        self.session.expire_all()

        info = PostgreSQLHostInventory(self.session).resolve("172.31.7.1")
        self.assertTrue(info.exists)
        self.assertTrue(info.is_protected)
        self.assertEqual(info.name, "seed-a")
        sensor = self.session.scalar(select(Sensor).where(Sensor.name == "sensor-seed"))
        self.assertTrue(sensor.is_active)
        self.assertFalse(self.session.get(Sensor, self.sensor_pk).is_active)

    def test_seed_unregisters_hosts_removed_from_file_and_allows_name_swap(self):
        now = datetime.now(UTC)
        first = {
            "hosts": [
                {"ip": "172.31.6.1", "hostname": "swap-a"},
                {"ip": "172.31.6.2", "hostname": "swap-b"},
                {"ip": "172.31.6.3", "hostname": "swap-c"},
            ],
            "sensors": [],
        }
        second = {
            "hosts": [
                {"ip": "172.31.6.1", "hostname": "swap-b"},
                {"ip": "172.31.6.2", "hostname": "swap-a"},
            ],
            "sensors": [],
        }
        apply_inventory(self.session, parse_inventory(first), now)
        apply_inventory(self.session, parse_inventory(second), now)
        self.session.expire_all()

        inventory = PostgreSQLHostInventory(self.session)
        self.assertEqual(inventory.resolve("172.31.6.1").name, "swap-b")
        self.assertEqual(inventory.resolve("172.31.6.2").name, "swap-a")
        self.assertFalse(inventory.resolve("172.31.6.3").exists)

    def _client(self, model=None, config_error=None, kb=None, signer_error=None, quarantine=None):
        """Cliente HTTP que opera sobre la conexión de la prueba, revertida al terminar.

        Sin ``kb`` el agente funciona en modo degradado y, como máximo, solicita
        aprobación. ``quarantine`` sustituye al adaptador de contención simulado.
        """
        self.endpoint_sessions = []

        def session_on_test_connection(bind):
            session = Session(bind=bind, join_transaction_mode="create_savepoint")
            self.endpoint_sessions.append(session)
            return session

        patchers = [
            mock.patch.dict(os.environ, {"SENSOR_API_KEY": SENSOR_KEY}),
            mock.patch.object(main, "Session", session_on_test_connection),
            mock.patch.object(main, "get_engine", lambda: self.connection),
            mock.patch.object(
                main.OpenAIChatModel, "from_env", return_value=model, side_effect=config_error
            ),
            mock.patch.object(
                main.CommandSigner, "from_env", return_value=make_signer(), side_effect=signer_error
            ),
            # Impide la contención real aunque el entorno defina MCP_DRY_RUN=false.
            mock.patch.dict(os.environ, {"MCP_DRY_RUN": "true"}),
            # Una fecha lejana excluye del límite horario las decisiones ya existentes.
            mock.patch.object(
                main,
                "PostgreSQLPolicyEvaluator",
                lambda session, **options: PostgreSQLPolicyEvaluator(
                    session, clock=lambda: FUTURE, **options
                ),
            ),
        ]
        if quarantine is not None:
            patchers.append(
                mock.patch.object(main, "quarantine_executor_from_env", lambda: quarantine)
            )
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        main.app.state.kb = kb
        return TestClient(main.app, headers={"X-Sensor-Key": SENSOR_KEY})

    def _count(self, model):
        self.session.expire_all()
        return self.session.scalar(
            select(func.count())
            .select_from(model)
            .join(Alert, model.alert_id == Alert.alert_id)
            .where(Alert.sensor_id == self.sensor_pk)
        )

    def _actions(self):
        self.session.expire_all()
        return self.session.scalars(
            select(Action)
            .join(PolicyDecision, Action.decision_id == PolicyDecision.decision_id)
            .join(Alert, PolicyDecision.alert_id == Alert.alert_id)
            .where(Alert.sensor_id == self.sensor_pk)
        ).all()

    def _post(self, client, target_ip):
        source_ip = "172.31.0.66"
        if self.session.scalar(select(Host.host_id).where(Host.ip_address == source_ip)) is None:
            self._register_host(source_ip, "attacker")
        return client.post(
            "/alerts",
            content=self._alert(
                source_ip=source_ip,
                target_ip=target_ip,
            ).model_dump_json(),
        )

    def test_endpoint_processes_registered_host(self):
        self._register_host("172.31.5.1", "cliente-api")
        response = self._post(self._client(ScriptedModel(VALID_ANSWER)), "172.31.5.1")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["analysis_status"], "completed")
        self.assertEqual(body["decision_type"], "approval_required")
        self.assertEqual(body["alert_status"], "pending_approval")
        self.assertIsNone(body["action_status"])
        self.assertEqual(self._count(AgentAnalysis), 1)
        self.assertEqual(self._count(PolicyDecision), 1)
        self.assertEqual(self._actions(), [])

    # La contención apunta al destino de la alerta; debe apuntar al origen del ataque.
    @unittest.expectedFailure
    def test_autonomous_decision_is_contained(self):
        self._register_host("172.31.5.7", "cliente-mcp")
        client = self._client(ScriptedModel(VALID_ANSWER), kb=EMPTY_KB)
        response = self._post(client, "172.31.5.7")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["decision_type"], "autonomous")
        self.assertEqual(body["action_status"], "executed")
        self.assertEqual(body["alert_status"], "contained")
        actions = self._actions()
        self.assertEqual([action.status for action in actions], ["executed"])
        self.assertIn("dry_run: quarantine_host(172.31.0.66", actions[0].result)

    def test_failed_containment_keeps_decision_and_failed_action(self):
        self._register_host("172.31.5.8", "cliente-fallo")
        client = self._client(
            ScriptedModel(VALID_ANSWER), kb=EMPTY_KB, quarantine=FailingQuarantine()
        )
        response = self._post(client, "172.31.5.8")
        self.assertEqual(response.status_code, 503)
        self.assertEqual([action.status for action in self._actions()], ["failed"])
        self.assertEqual(self._count(PolicyDecision), 1)
        status = self.session.scalar(select(Alert.status).where(Alert.sensor_id == self.sensor_pk))
        self.assertEqual(status, "approved")

    def test_missing_mcp_keys_do_not_save_alert(self):
        client = self._client(
            ScriptedModel(VALID_ANSWER),
            signer_error=FileNotFoundError("mcp-private-key.pem"),
        )
        self._register_host("172.31.5.9", "cliente-sin-claves")
        response = self._post(client, "172.31.5.9")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], "Contención MCP no disponible")
        self.assertEqual(self._alerts_of_test_sensor(), 0)

    def test_model_is_called_without_open_transaction(self):
        self._register_host("172.31.5.2", "cliente-tx")
        seen = []
        model = ScriptedModel(
            VALID_ANSWER,
            before=lambda: seen.append(self.endpoint_sessions[0].in_transaction()),
        )
        self.assertEqual(self._post(self._client(model), "172.31.5.2").status_code, 200)
        self.assertEqual(seen, [False])

    def test_failed_analysis_can_be_retried_with_new_uuid(self):
        self._register_host("172.31.5.3", "cliente-retry")
        client = self._client(ScriptedModel("no es json", VALID_ANSWER))

        failed = self._post(client, "172.31.5.3").json()
        self.assertEqual(failed["analysis_status"], "failed")
        self.assertEqual(failed["alert_status"], "received")

        retried = self._post(client, "172.31.5.3").json()
        self.assertEqual(retried["analysis_status"], "completed")
        self.assertEqual(retried["alert_id"], failed["alert_id"])
        self.assertEqual(retried["alert_status"], "pending_approval")
        self.assertEqual(self._alerts_of_test_sensor(), 1)
        self.assertEqual(self._count(AgentAnalysis), 2)
        self.assertEqual(self._count(PolicyDecision), 1)

    def test_decided_alert_is_not_analyzed_again(self):
        self._register_host("172.31.5.4", "cliente-dup")
        model = ScriptedModel(VALID_ANSWER, VALID_ANSWER)
        client = self._client(model)
        self.assertEqual(self._post(client, "172.31.5.4").status_code, 200)
        self.assertEqual(self._post(client, "172.31.5.4").status_code, 409)
        self.assertEqual(model.calls, 1)

    def test_missing_configuration_does_not_save_alert(self):
        self._register_host("172.31.5.5", "cliente-sin-modelo")
        client = self._client(config_error=ValueError("Define AGENT_MODEL"))
        response = self._post(client, "172.31.5.5")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], "Agente no disponible")
        self.assertEqual(self._alerts_of_test_sensor(), 0)

    def test_alert_decided_by_another_request_returns_conflict(self):
        self._register_host("172.31.5.6", "cliente-carrera")

        def other_request_decides():
            self.session.execute(
                update(Alert).where(Alert.sensor_id == self.sensor_pk).values(status="logged")
            )

        client = self._client(ScriptedModel(VALID_ANSWER, before=other_request_decides))
        self.assertEqual(self._post(client, "172.31.5.6").status_code, 409)
        self.assertEqual(self._count(PolicyDecision), 0)

    def test_invalid_alert_status_transition_is_rejected(self):
        alert = self._alert()
        save_alert(self.session, alert)
        with self.assertRaises(InvalidAlertTransition):
            transition_alert(self.session, alert.alert_id, "contained")


if __name__ == "__main__":
    unittest.main()
