"""Pruebas del motor de políticas."""

import unittest
from datetime import UTC, datetime, timedelta

from app.alerts import HostKind
from app.policy import (
    ActionProposal,
    DecisionType,
    PolicyConfig,
    PolicyEngine,
)

NOW = datetime(2026, 10, 15, 19, 0, tzinfo=UTC)


def proposal(**overrides):
    values = {
        "action": "quarantine_host",
        "host_id": "client-a",
        "anomaly_score": 0.9,
        "dst_ports_distinct": 121,
        "confidence": 0.9,
        "ttl_min": None,
        "reversible": True,
        "observed_at": NOW,
    }
    values.update(overrides)
    return ActionProposal(**values)


class PolicyEngineTests(unittest.TestCase):
    def engine(self, **kwargs):
        return PolicyEngine(clock=lambda: NOW, **kwargs)

    def test_high_confidence_allows_autonomous_action(self):
        result = self.engine().evaluate(proposal())
        self.assertEqual(result.decision.type, DecisionType.AUTONOMOUS)
        self.assertEqual(result.decision.ttl_min, 30)

    def test_few_ports_require_approval_however_confident_the_model_is(self):
        for ports, expected in (
            (14, DecisionType.APPROVAL_REQUIRED),
            (15, DecisionType.AUTONOMOUS),
        ):
            with self.subTest(ports=ports):
                result = self.engine().evaluate(
                    proposal(anomaly_score=1.0, confidence=1.0, dst_ports_distinct=ports)
                )
                self.assertEqual(result.decision.type, expected)

    def test_invalid_number_of_ports_is_rejected(self):
        for ports in (-1, 1.5, True, None):
            with self.subTest(ports=ports):
                result = self.engine().evaluate(proposal(dst_ports_distinct=ports))
                self.assertEqual(result.decision.type, DecisionType.REJECTED)

    def test_old_evidence_requires_approval(self):
        for minutes, expected in (
            (15, DecisionType.AUTONOMOUS),
            (16, DecisionType.APPROVAL_REQUIRED),
        ):
            with self.subTest(minutes=minutes):
                observed_at = NOW - timedelta(minutes=minutes)
                result = self.engine().evaluate(proposal(observed_at=observed_at))
                self.assertEqual(result.decision.type, expected)

    def test_without_model_assessment_is_never_autonomous(self):
        for score, expected in (
            (1.0, DecisionType.APPROVAL_REQUIRED),
            (0.4, DecisionType.APPROVAL_REQUIRED),
            (0.39, DecisionType.LOG_ONLY),
        ):
            with self.subTest(score=score):
                result = self.engine().evaluate(proposal(anomaly_score=score, confidence=None))
                self.assertEqual(result.decision.type, expected)

    def test_origin_that_cannot_be_isolated_is_escalated(self):
        for kind, reason in (
            (HostKind.PROTECTED, "protegido"),
            (HostKind.UNREGISTERED, "inventario"),
        ):
            for confidence in (0.9, None):
                with self.subTest(kind=kind, confidence=confidence):
                    result = self.engine().evaluate(proposal(host_kind=kind, confidence=confidence))
                    self.assertEqual(result.decision.type, DecisionType.ESCALATED)
                    self.assertIn(reason, result.decision.reason)

    def test_model_cannot_dismiss_an_anomaly_in_a_protected_host(self):
        for kind, expected in (
            (HostKind.PROTECTED, DecisionType.ESCALATED),
            (HostKind.UNREGISTERED, DecisionType.LOG_ONLY),
        ):
            with self.subTest(kind=kind):
                result = self.engine().evaluate(proposal(host_kind=kind, confidence=0.1))
                self.assertEqual(result.decision.type, expected)

    def test_external_origin_always_requires_approval_to_be_blocked(self):
        for confidence, expected in (
            (1.0, DecisionType.APPROVAL_REQUIRED),
            (None, DecisionType.APPROVAL_REQUIRED),
            (0.1, DecisionType.LOG_ONLY),
        ):
            with self.subTest(confidence=confidence):
                result = self.engine().evaluate(
                    proposal(
                        action="block_ip",
                        host_id="203.0.113.25",
                        host_kind=HostKind.EXTERNAL,
                        anomaly_score=1.0,
                        confidence=confidence,
                    )
                )
                self.assertEqual(result.decision.type, expected)

    def test_action_must_correspond_to_the_origin(self):
        for action, kind in (
            ("block_ip", HostKind.REGISTERED),
            ("block_ip", HostKind.PROTECTED),
            ("quarantine_host", HostKind.EXTERNAL),
        ):
            with self.subTest(action=action, kind=kind):
                result = self.engine().evaluate(proposal(action=action, host_kind=kind))
                self.assertEqual(result.decision.type, DecisionType.REJECTED)

    def test_low_score_is_not_escalated(self):
        result = self.engine().evaluate(proposal(host_kind=HostKind.PROTECTED, anomaly_score=0.39))
        self.assertEqual(result.decision.type, DecisionType.LOG_ONLY)

    def test_policy_list_protects_hosts_regardless_of_the_inventory(self):
        for name in ("backend", "BACKEND", " backend "):
            with self.subTest(name=name):
                result = self.engine().evaluate(proposal(host_id=name, confidence=1.0))
                self.assertEqual(result.decision.type, DecisionType.ESCALATED)

    def test_contained_origin_is_only_logged(self):
        result = self.engine().evaluate(proposal(already_contained=True))
        self.assertEqual(result.decision.type, DecisionType.LOG_ONLY)
        self.assertIn("ya está contenido", result.decision.reason)

    def test_medium_confidence_requires_approval(self):
        result = self.engine().evaluate(proposal(confidence=0.70))
        self.assertEqual(result.decision.type, DecisionType.APPROVAL_REQUIRED)

    def test_low_confidence_is_log_only(self):
        result = self.engine().evaluate(proposal(confidence=0.20))
        self.assertEqual(result.decision.type, DecisionType.LOG_ONLY)

    def test_autonomous_limit_requires_approval(self):
        previous = [NOW - timedelta(minutes=10 + index) for index in range(3)]
        result = self.engine(autonomous_action_times=previous).evaluate(proposal())
        self.assertEqual(result.decision.type, DecisionType.APPROVAL_REQUIRED)
        self.assertIn("límite", result.decision.reason)

    def test_old_actions_do_not_count(self):
        previous = [NOW - timedelta(hours=2)]
        result = self.engine(autonomous_action_times=previous).evaluate(proposal())
        self.assertEqual(result.decision.type, DecisionType.AUTONOMOUS)

    def test_action_limit_is_recorded_after_execution(self):
        engine = self.engine()
        for _ in range(3):
            self.assertEqual(
                engine.evaluate(proposal()).decision.type,
                DecisionType.AUTONOMOUS,
            )
            engine.record_autonomous_action()
        result = engine.evaluate(proposal())
        self.assertEqual(result.decision.type, DecisionType.APPROVAL_REQUIRED)

    def test_invalid_proposals_are_rejected(self):
        invalid = (
            proposal(action="delete_host"),
            proposal(host_id=""),
            proposal(already_contained=1),
            proposal(anomaly_score=1.1),
            proposal(confidence=-0.1),
            proposal(ttl_min=31),
            proposal(reversible=False),
        )
        for candidate in invalid:
            with self.subTest(candidate=candidate):
                self.assertEqual(
                    self.engine().evaluate(candidate).decision.type,
                    DecisionType.REJECTED,
                )

    def test_missing_ttl_uses_default_ttl(self):
        result = self.engine().evaluate(proposal(ttl_min=None))
        self.assertEqual(result.decision.type, DecisionType.AUTONOMOUS)
        self.assertEqual(result.decision.ttl_min, 30)

    def test_non_finite_scores_are_rejected(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                result = self.engine().evaluate(proposal(anomaly_score=value))
                self.assertEqual(result.decision.type, DecisionType.REJECTED)

    def test_invalid_runtime_types_are_rejected(self):
        invalid = (
            proposal(anomaly_score="0.9"),
            proposal(confidence=True),
            proposal(ttl_min=True),
            proposal(reversible=1),
            proposal(host_kind="registered"),
        )
        for candidate in invalid:
            with self.subTest(candidate=candidate):
                self.assertEqual(
                    self.engine().evaluate(candidate).decision.type,
                    DecisionType.REJECTED,
                )

    def test_invalid_configuration_is_rejected(self):
        with self.assertRaises(ValueError):
            PolicyEngine(config=PolicyConfig(max_ttl_min=10))

    def test_empty_protected_hosts_are_rejected(self):
        with self.assertRaises(ValueError):
            PolicyEngine(config=PolicyConfig(protected_hosts=frozenset()))


if __name__ == "__main__":
    unittest.main()
