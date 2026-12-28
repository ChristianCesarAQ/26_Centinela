"""Pruebas de la evaluación de decisiones, sin modelo de lenguaje ni RAG."""

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from app.agent.evaluate import load_cases, model_influence, regressions, summarize
from app.policy import DecisionType, PolicyConfig
from tests.test_alerts import valid_alert

AUTONOMOUS, APPROVAL, LOG = (
    DecisionType.AUTONOMOUS,
    DecisionType.APPROVAL_REQUIRED,
    DecisionType.LOG_ONLY,
)
ATTACKER, ADMIN = "172.31.252.20", "172.31.252.30"


def item(source_ip, seconds, attack=None, score=0.9, ports=121):
    return {
        "source_ip": source_ip,
        "target_ip": "172.31.252.10",
        "observed_s": seconds,
        "score": score,
        "features": valid_alert().features.model_dump(exclude_none=True)
        | {"dst_ports_distinct": ports},
        "profile": "slow_scan" if attack is not None else "admin",
        "attack_s": attack,
    }


def cases_of(*items):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "alerts.json"
        path.write_text(json.dumps({"alerts": items}), encoding="utf-8")
        return load_cases(path)


class DecisionEvaluationTests(unittest.TestCase):
    def test_history_is_limited_to_the_same_attack(self):
        cases = cases_of(
            item(ATTACKER, 10, attack=5),
            item(ADMIN, 11),
            item(ATTACKER, 13, attack=5),
            item(ATTACKER, 60, attack=55),
            item(ADMIN, 90),
        )
        self.assertEqual([len(case.previous) for case in cases], [0, 0, 1, 0, 1])

    def test_attack_counts_once_with_its_most_protective_decision(self):
        cases = cases_of(item(ATTACKER, 10, attack=5), item(ATTACKER, 13, attack=5))
        totals = summarize(cases, [[0.2, 0.2], [0.7, 0.9]], PolicyConfig())
        self.assertEqual(totals["attack"], Counter({APPROVAL: 1, AUTONOMOUS: 1}))

    def test_model_influence_counts_only_the_decisions_it_changes(self):
        cases = cases_of(item(ATTACKER, 10, attack=5), item(ADMIN, 11, ports=3))
        changes = model_influence(cases, [[0.9, 0.7], [0.9, 0.2]], PolicyConfig())
        self.assertEqual(
            changes,
            Counter({("attack", AUTONOMOUS, APPROVAL): 1, ("legitimate", APPROVAL, LOG): 1}),
        )

    def test_every_legitimate_alert_counts(self):
        cases = cases_of(item(ADMIN, 10), item(ADMIN, 60))
        totals = summarize(cases, [[0.9], [0.2]], PolicyConfig())
        self.assertEqual(totals["legitimate"], Counter({AUTONOMOUS: 1, LOG: 1}))

    def test_limits_and_score_are_applied_by_the_real_policy(self):
        cases = cases_of(item(ATTACKER, 10, attack=5, score=0.5))
        self.assertEqual(
            summarize(cases, [[0.99]], PolicyConfig())["attack"], Counter({APPROVAL: 1})
        )

    def test_number_of_ports_reaches_the_policy(self):
        cases = cases_of(item(ADMIN, 10, ports=3))
        self.assertEqual(
            summarize(cases, [[0.99]], PolicyConfig())["legitimate"], Counter({APPROVAL: 1})
        )

    def test_regressions_cover_innocent_hosts_and_obvious_attacks(self):
        cases = cases_of(item(ADMIN, 10), item(ATTACKER, 20, attack=15) | {"profile": "fast_scan"})
        self.assertEqual(regressions(cases, [[0.2], [0.9]], PolicyConfig()), [])
        self.assertEqual(len(regressions(cases, [[0.9], [0.9]], PolicyConfig())), 1)
        self.assertEqual(len(regressions(cases, [[0.2], [0.7]], PolicyConfig())), 1)

    def test_unanswered_alert_needs_a_person(self):
        cases = cases_of(item(ADMIN, 10))
        self.assertEqual(
            summarize(cases, [[None]], PolicyConfig())["legitimate"], Counter({APPROVAL: 1})
        )


if __name__ == "__main__":
    unittest.main()
