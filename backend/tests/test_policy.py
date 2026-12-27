"""Pruebas del motor de políticas."""

import unittest
from datetime import UTC, datetime, timedelta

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
        "confidence": 0.9,
        "ttl_min": None,
        "reversible": True,
        "host_exists": True,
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

    def test_protected_host_is_rejected_without_model_assessment(self):
        result = self.engine().evaluate(proposal(host_protected=True, confidence=None))
        self.assertEqual(result.decision.type, DecisionType.REJECTED)

    def test_protected_host_is_always_rejected(self):
        result = self.engine().evaluate(proposal(host_id="backend", confidence=1.0))
        self.assertEqual(result.decision.type, DecisionType.REJECTED)
        self.assertIn("protegida", result.decision.reason)

    def test_inventory_protected_host_is_always_rejected(self):
        result = self.engine().evaluate(
            proposal(host_id="client-a", confidence=1.0, host_protected=True)
        )
        self.assertEqual(result.decision.type, DecisionType.REJECTED)
        self.assertIn("inventario", result.decision.reason)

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
            proposal(host_exists=False),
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

    def test_protected_host_matching_is_case_insensitive(self):
        result = self.engine().evaluate(proposal(host_id="BACKEND"))
        self.assertEqual(result.decision.type, DecisionType.REJECTED)

    def test_protected_host_matching_ignores_surrounding_whitespace(self):
        result = self.engine().evaluate(proposal(host_id=" backend "))
        self.assertEqual(result.decision.type, DecisionType.REJECTED)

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
            proposal(host_exists="yes"),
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
