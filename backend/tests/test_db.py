"""Pruebas de persistencia; requieren PostgreSQL con las migraciones aplicadas."""

import json
import unittest
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.agent import AgentDependencies, AlertAgent, RetrievedContext
from app.agent.adapters import (
    PerCallAlertHistory,
    PostgreSQLAnalysisRecorder,
    PostgreSQLHostInventory,
    PostgreSQLPolicyEvaluator,
)
from app.agent.models import AnalysisRecord, AnalysisStatus
from app.alerts import HostKind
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
    is_contained,
    save_alert,
    transition_alert,
)
from app.db.seed import Inventory, apply_inventory
from app.mcp import (
    ActionExecutionError,
    CommandSigner,
    DryRunQuarantineExecutor,
    SignedCommandExecutor,
    close_lost_containments,
    create_signed_action,
    execute_persisted_action,
    keep_action,
    release_action,
    release_expired_actions,
)
from app.policy import DecisionType
from tests.database import FUTURE, DatabaseTestCase
from tests.test_alerts import valid_alert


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


class PersistenceTests(DatabaseTestCase):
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
        alert, action = self._executed_action()
        self.assertIn("dry_run", action.result)
        self.assertEqual(action.status, "executed")
        self.assertEqual(action.expires_at, alert.observed_at + timedelta(minutes=31))
        self.assertEqual(self.session.get(Alert, alert.alert_id).status, "contained")

    def _executed_action(self, ttl_min=30):
        alert = self._alert()
        self._register_host(alert.source_ip, "origen")
        save_alert(self.session, alert)
        decision = PolicyDecision(
            alert_id=alert.alert_id,
            target_host_id=self.session.scalar(
                select(Host.host_id).where(Host.ip_address == alert.source_ip)
            ),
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

    def test_repeated_release_failure_is_audited_once(self):
        _, action = self._executed_action()
        for minutes in (1, 2):
            release_expired_actions(
                self.session,
                FailingQuarantine(),
                clock=lambda minutes=minutes: action.expires_at + timedelta(minutes=minutes),
            )
        self.assertEqual(action.status, "executed")
        self.assertEqual(self._audited("action_release_failed", action), 1)

    def _audited(self, event_type, action):
        return self.session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.event_type == event_type,
                AuditEvent.entity_id == str(action.action_id),
            )
        )

    def test_lost_containment_is_closed_and_the_host_can_be_isolated_again(self):
        alert, action = self._executed_action()
        action.expires_at = None  # mantenida por un administrador
        host_id = self.session.get(PolicyDecision, action.decision_id).target_host_id
        self.assertTrue(is_contained(self.session, host_id))
        executor = Mock(is_isolated=Mock(return_value=False))
        self.assertEqual(close_lost_containments(self.session, executor), 1)
        self.assertEqual(action.status, "released")
        self.assertEqual(self.session.get(Alert, alert.alert_id).status, "reverted")
        self.assertFalse(is_contained(self.session, host_id))
        self.assertEqual(self._audited("containment_lost", action), 1)
        executor.release_host.assert_not_called()

    def test_containment_stays_open_unless_its_loss_is_confirmed(self):
        _, action = self._executed_action()
        for inspection in ({"return_value": True}, {"side_effect": ActionExecutionError("caído")}):
            with self.subTest(inspection):
                executor = Mock(is_isolated=Mock(**inspection))
                self.assertEqual(close_lost_containments(self.session, executor), 0)
                self.assertEqual(action.status, "executed")

    def test_history_returns_only_recent_alerts_of_the_same_origin(self):
        def save(source_ip, seconds, ports):
            end = FUTURE - timedelta(seconds=seconds)
            alert = self._alert(
                source_ip=source_ip,
                window_start=end - timedelta(seconds=10),
                observed_at=end,
                window_end=end,
            )
            features = alert.features.model_copy(update={"dst_ports_distinct": ports})
            alert = alert.model_copy(update={"features": features})
            save_alert(self.session, alert)
            return alert

        for source_ip, seconds, ports in (
            ("172.31.9.5", 2 * 3600, 1),
            ("172.31.9.5", 60, 2),
            ("172.31.9.5", 6, 4),
            ("172.31.9.6", 5, 99),
        ):
            save(source_ip, seconds, ports)
        current = save("172.31.9.5", 0, 9)
        history = PerCallAlertHistory(lambda: nullcontext(self.session)).previous(current)
        self.assertEqual([item.dst_ports_distinct for item in history], [4, 2])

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
            self._register_host(target_ip, "destino")
        alert = self._alert(source_ip=ip, target_ip=target_ip)
        self.assertTrue(save_alert(self.session, alert))
        record = agent.analyze(alert)
        return record, self.session.get(Alert, alert.alert_id).status

    def test_host_only_seen_in_alert_is_escalated(self):
        record, status = self._process(self._agent(), "172.31.9.1")
        self.assertEqual(record.decision_type, DecisionType.ESCALATED)
        self.assertIsNone(record.target_host_id)
        self.assertEqual(status, "escalated")

    def test_protected_host_from_inventory_is_escalated(self):
        self._register_host("172.31.9.2", "infra-test", protected=True)
        record, status = self._process(self._agent(), "172.31.9.2")
        self.assertEqual(record.decision_type, DecisionType.ESCALATED)
        self.assertIn("protegido", record.decision_reason)
        self.assertEqual(status, "escalated")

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
        self.assertIs(info.kind, HostKind.PROTECTED)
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
        self.assertIs(inventory.resolve("172.31.6.3").kind, HostKind.UNREGISTERED)

    def test_invalid_alert_status_transition_is_rejected(self):
        alert = self._alert()
        save_alert(self.session, alert)
        with self.assertRaises(InvalidAlertTransition):
            transition_alert(self.session, alert.alert_id, "contained")


if __name__ == "__main__":
    unittest.main()
