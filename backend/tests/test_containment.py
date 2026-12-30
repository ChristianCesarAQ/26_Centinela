"""Pruebas de las órdenes de contención y de su ciclo de vida en la base de datos."""

import unittest
from datetime import UTC, datetime, timedelta

import httpx2
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import func, select

from app.containment import (
    ActionAuthorizationError,
    ContainmentClient,
    ContainmentError,
    ContainmentMonitor,
    OrderSigner,
    apply_status,
    contain,
    is_simulated,
    keep_action,
    release_action,
)
from app.containment.client import OutcomeUnknown
from app.containment.monitor import MonitorError
from app.containment.orders import ORDER_VALIDITY
from app.db.models import (
    Action,
    Alert,
    AlertStatusHistory,
    AuditEvent,
    Host,
    PolicyDecision,
    User,
)
from app.db.repository import is_contained, save_alert, transition_alert
from tests.containment_lab import ContainmentLab
from tests.database import DatabaseTestCase

SOURCE = "172.31.0.66"


class SignerTests(unittest.TestCase):
    def test_only_p256_keys_are_accepted(self):
        key = ec.generate_private_key(ec.SECP384R1()).private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        with self.assertRaisesRegex(ValueError, "P-256"):
            OrderSigner(key)


class ClientTests(unittest.TestCase):
    def _client(self, response):
        transport = httpx2.MockTransport(lambda request: response)
        return ContainmentClient(httpx2.Client(transport=transport, base_url="http://prueba"))

    def test_unexpected_replies_leave_the_outcome_unknown(self):
        for response in (
            httpx2.Response(500, json={"detail": "error"}),
            httpx2.Response(200, text="<html>"),
            httpx2.Response(200, json={"state": "inventado"}),
        ):
            with self.subTest(response), self.assertRaises(OutcomeUnknown):
                self._client(response).get("a" * 43)


class ActionTestCase(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self._register_host(SOURCE, "origen")
        user = User(
            username="admin-prueba", email="a@example.test", password_hash="!", role="admin"
        )
        self.session.add(user)
        self.session.commit()
        self.admin = user.user_id
        self.session.commit()

    def _decision(self, decision_type="autonomous", ttl_min=30, seconds=0):
        """Alerta aprobada con una decisión que autoriza el aislamiento de su origen."""
        end = self._alert().window_end + timedelta(seconds=seconds)
        alert = self._alert(
            source_ip=SOURCE,
            window_start=end - timedelta(seconds=10),
            observed_at=end,
            window_end=end,
        )
        save_alert(self.session, alert)
        decision = PolicyDecision(
            alert_id=alert.alert_id,
            target_host_id=self.session.scalar(
                select(Host.host_id).where(Host.ip_address == SOURCE)
            ),
            proposed_action="quarantine_host",
            confidence=0.95,
            reversible=True,
            ttl_min=ttl_min,
            decision_type=decision_type,
            reason="prueba",
            autonomous_actions_in_window=0,
        )
        self.session.add(decision)
        self.session.flush()
        transition_alert(self.session, alert.alert_id, "approved", "prueba")
        decision_id = decision.decision_id
        self.session.commit()
        return decision_id

    def _contained(self, lab, **decision):
        action_id, status = contain(self.session, self._decision(**decision), lab.gateway)
        self.assertEqual(status, "executed")
        return action_id

    def _monitor(self, lab, clock=lambda: datetime.now(UTC)):
        return ContainmentMonitor(self.new_session, gateway=lambda: lab.gateway, clock=clock)

    def _action(self, action_id):
        self.session.rollback()
        self.session.expire_all()
        action = self.session.get(Action, action_id)
        self.session.expunge(action)
        self.session.rollback()
        return action

    def _alert_status(self):
        status = self.session.scalar(select(Alert.status).where(Alert.sensor_id == self.sensor_pk))
        self.session.rollback()
        return status

    def _audited(self, event_type, action_id, user_id=None):
        count = self.session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.event_type == event_type,
                AuditEvent.entity_id == str(action_id),
                AuditEvent.user_id.is_not_distinct_from(user_id),
            )
        )
        self.session.rollback()
        return count


class ContainTests(ActionTestCase):
    def test_isolation_is_recorded_as_reported_by_the_service(self):
        lab = ContainmentLab()
        action = self._action(self._contained(lab, ttl_min=20))
        self.assertEqual(action.expires_at - action.executed_at, timedelta(minutes=20))
        self.assertIs(is_simulated(action), False)
        self.assertEqual(self._alert_status(), "contained")
        self.assertEqual(self._audited("action_executed", action.action_id), 1)
        self.assertEqual(len(lab.network.isolated), 1)

    def test_service_does_not_trust_the_database(self):
        # El host consta como aislable en PostgreSQL, pero no en el inventario del servicio.
        lab = ContainmentLab(hosts=())
        action_id, status = contain(self.session, self._decision(), lab.gateway)
        self.assertEqual(status, "failed")
        self.assertIn("protegido", self._action(action_id).result)
        self.assertEqual(self._alert_status(), "approved")
        self.assertEqual(lab.network.isolated, set())

    def test_unreviewed_decision_is_not_ordered(self):
        lab = ContainmentLab()
        with self.assertRaises(ActionAuthorizationError):
            contain(
                self.session, self._decision("approval_required"), lab.gateway, allow_reviewed=True
            )
        self.assertEqual(lab.orders, 0)


class OutageTests(ActionTestCase):
    def test_order_without_reply_is_confirmed_later_without_repeating_it(self):
        lab = ContainmentLab(outage="mute")
        action_id, status = contain(self.session, self._decision(), lab.gateway)
        self.assertEqual(status, "pending")
        lab.outage = None
        self._monitor(lab).run_once()
        self.assertEqual(self._action(action_id).status, "executed")
        self.assertEqual(self._alert_status(), "contained")
        self.assertEqual(lab.orders, 1)

    def test_undelivered_order_is_sent_again_while_it_is_valid(self):
        lab = ContainmentLab(outage="down")
        action_id, status = contain(self.session, self._decision(), lab.gateway)
        self.assertEqual(status, "pending")
        lab.outage = None
        self._monitor(lab).run_once()
        self.assertEqual(self._action(action_id).status, "executed")

    def test_undelivered_order_fails_when_its_validity_ends(self):
        lab = ContainmentLab(outage="down")
        action_id, _ = contain(self.session, self._decision(), lab.gateway)
        lab.outage = None
        self._monitor(lab, lambda: datetime.now(UTC) + ORDER_VALIDITY).run_once()
        self.assertEqual(self._action(action_id).status, "failed")
        self.assertEqual(self._audited("action_failed", action_id), 1)
        self.assertEqual(lab.orders, 0)

    def test_outage_does_not_close_a_containment(self):
        lab = ContainmentLab()
        action_id = self._contained(lab)
        lab.outage = "down"
        with self.assertRaises(ContainmentError):
            self._monitor(lab).run_once()
        self.assertEqual(self._action(action_id).status, "executed")


class ReleaseTests(ActionTestCase):
    def test_manual_release_records_who_ordered_it(self):
        lab = ContainmentLab()
        action_id = self._contained(lab)
        release_action(self.session, action_id, lab.gateway, self.admin)
        action = self._action(action_id)
        self.assertEqual((action.status, action.expires_at), ("released", None))
        self.assertEqual(self._alert_status(), "reverted")
        self.assertEqual(self._audited("action_manually_released", action_id, self.admin), 1)
        changed_by = self.session.scalar(
            select(AlertStatusHistory.changed_by).where(AlertStatusHistory.new_status == "reverted")
        )
        self.assertEqual(changed_by, self.admin)
        self.assertEqual(lab.network.isolated, set())

    def test_failed_release_can_be_repeated(self):
        lab = ContainmentLab()
        action_id = self._contained(lab)
        lab.network.failing = True
        with self.assertRaises(ContainmentError):
            release_action(self.session, action_id, lab.gateway, self.admin)
        self.assertEqual(self._action(action_id).status, "executed")
        self.assertEqual(self._audited("action_release_failed", action_id, self.admin), 1)
        lab.network.failing = False
        release_action(self.session, action_id, lab.gateway, self.admin)
        self.assertEqual(self._action(action_id).status, "released")

    def test_kept_containment_loses_its_expiry(self):
        lab = ContainmentLab()
        action_id = self._contained(lab)
        keep_action(self.session, action_id, lab.gateway, self.admin)
        self.assertIsNone(self._action(action_id).expires_at)
        self.assertEqual(self._audited("action_ttl_disabled", action_id, self.admin), 1)
        self._monitor(lab).run_once()
        self.assertEqual(self._action(action_id).status, "executed")

    def test_status_read_before_keeping_it_does_not_restore_the_expiry(self):
        lab = ContainmentLab()
        action_id = self._contained(lab)
        before = lab.gateway.client.get(self._action(action_id).command_nonce)
        keep_action(self.session, action_id, lab.gateway, self.admin)
        with self.session.begin():
            apply_status(self.session, action_id, before)
        self.assertIsNone(self._action(action_id).expires_at)

    def test_expired_containment_cannot_be_kept(self):
        lab = ContainmentLab()
        action_id = self._contained(lab)
        self._expire(lab)
        with self.assertRaises(ActionAuthorizationError):
            keep_action(self.session, action_id, lab.gateway, self.admin)
        self.assertEqual(self._action(action_id).status, "released")

    def _expire(self, lab):
        lab.service._clock = lambda: datetime.now(UTC) + timedelta(hours=1)
        lab.service.review()

    def test_expiry_decided_by_the_service_reaches_the_database(self):
        lab = ContainmentLab()
        action_id = self._contained(lab)
        self._expire(lab)
        monitor = self._monitor(lab)
        monitor.run_once()
        monitor.run_once()
        self.assertEqual(self._action(action_id).status, "released")
        self.assertEqual(self._alert_status(), "reverted")
        self.assertEqual(self._audited("action_released", action_id), 1)

    def test_repeated_expiry_failure_is_audited_once(self):
        lab = ContainmentLab()
        action_id = self._contained(lab)
        lab.network.failing = True
        for _ in range(2):
            self._expire(lab)
            self._monitor(lab).run_once()
        self.assertEqual(self._action(action_id).status, "executed")
        self.assertEqual(self._audited("action_release_failed", action_id), 1)

    def test_lost_containment_is_closed_and_the_host_can_be_isolated_again(self):
        lab = ContainmentLab()
        action_id = self._contained(lab)
        lab.network.isolated.clear()
        lab.service.review()
        self._monitor(lab).run_once()
        self.assertEqual(self._audited("containment_lost", action_id), 1)
        host_id = self.session.scalar(select(Host.host_id).where(Host.ip_address == SOURCE))
        self.assertFalse(is_contained(self.session, host_id))
        self.session.rollback()
        self._contained(lab, seconds=60)

    def test_containment_unknown_to_the_service_is_reported_and_stays_open(self):
        action_id = self._contained(ContainmentLab())
        with self.assertRaisesRegex(MonitorError, "comprobar a mano"):
            self._monitor(ContainmentLab()).run_once()
        self.assertEqual(self._action(action_id).status, "executed")


if __name__ == "__main__":
    unittest.main()
