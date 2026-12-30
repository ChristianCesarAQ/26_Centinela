"""Pruebas de persistencia; requieren PostgreSQL con las migraciones aplicadas."""

import json
import unittest
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select, text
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
    Host,
    PolicyDecision,
    Sensor,
)
from app.db.repository import (
    InvalidAlertTransition,
    UnknownSensorError,
    save_alert,
    transition_alert,
)
from app.db.seed import Inventory, apply_inventory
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
