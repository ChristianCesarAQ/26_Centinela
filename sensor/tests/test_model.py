"""Pruebas del entrenamiento y de la escala del score."""

import unittest
from unittest import mock

import numpy as np

import model
import train_model
from evaluation.evaluate import regressions


def vector(ports, targets, failed):
    return dict(zip(train_model.ATTRIBUTES, (ports, targets, failed), strict=True))


class ScoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(0)
        browsing = np.column_stack(
            [rng.integers(1, 4, 900), rng.integers(1, 4, 900), np.zeros(900)]
        )
        monitoring = np.column_stack(
            [rng.integers(1, 5, 100), rng.integers(5, 15, 100), rng.integers(0, 10, 100)]
        )
        cls.bundle = train_model.fit(np.vstack([browsing, monitoring]).astype(float))

    def setUp(self):
        patcher = mock.patch.object(model, "_bundle", self.bundle)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _score(self, *values):
        return model.score_vector(vector(*values))

    def test_usual_activity_is_normal(self):
        for values in ((2, 2, 0), (2, 10, 5)):
            result = self._score(*values)
            self.assertEqual(result["prediction"], 1)
            self.assertLess(result["score"], model.ANOMALY_SCORE)

    def test_score_grows_with_the_size_of_the_scan(self):
        scores = [self._score(ports, 1, ports)["score"] for ports in (30, 100, 1000)]
        self.assertGreater(scores[0], model.ANOMALY_SCORE)
        self.assertEqual(scores, sorted(set(scores)))
        self.assertLess(scores[-1], 1)

    def test_prediction_and_score_share_the_same_limit(self):
        likelihoods = [0.5, 0, -0.99, -1.01, -1.4, -50]
        fake = mock.Mock(score_samples=mock.Mock(return_value=np.array(likelihoods)))
        with mock.patch.dict(self.bundle, model=fake, typical=0, limit=-1):
            results = model.score_vectors([vector(1, 1, 0)] * len(likelihoods))
        self.assertEqual([r["prediction"] for r in results], [1, 1, 1, -1, -1, -1])
        self.assertEqual(
            [r["score"] > model.ANOMALY_SCORE for r in results], [False] * 3 + [True] * 3
        )
        self.assertEqual([results[0]["score"], results[1]["score"]], [0, 0])

    def test_usual_values_come_from_hosts_with_a_similar_reach(self):
        browsing, monitoring = (model.usual_max(vector(300, targets, 300)) for targets in (2, 10))
        self.assertEqual(browsing["failed_connections"], 0)
        self.assertGreaterEqual(monitoring["failed_connections"], 5)
        self.assertEqual(browsing["dst_ips_distinct"], monitoring["dst_ips_distinct"])

    def test_usual_values_exist_for_an_unprecedented_reach(self):
        usual = model.usual_max(vector(1, 5000, 5000))
        self.assertEqual(set(usual), set(train_model.ATTRIBUTES))
        self.assertLess(usual["dst_ips_distinct"], 15)

    def test_missing_attribute_is_reported(self):
        with self.assertRaisesRegex(ValueError, "failed_connections"):
            model.score_vector({"dst_ports_distinct": 1, "dst_ips_distinct": 1})


class RegressionTests(unittest.TestCase):
    def _metrics(self, f1=0.97, per_host_hour=1.0, autonomous=0):
        return {
            "windows": {"f1": f1},
            "false_alerts": {"per_host_hour": per_host_hour, "autonomous": autonomous},
        }

    def test_worse_models_are_rejected(self):
        self.assertEqual(regressions(self._metrics()), [])
        for change in ({"f1": 0.8}, {"f1": None}, {"per_host_hour": 10}, {"autonomous": 1}):
            with self.subTest(change):
                self.assertEqual(len(regressions(self._metrics(**change))), 1)


if __name__ == "__main__":
    unittest.main()
