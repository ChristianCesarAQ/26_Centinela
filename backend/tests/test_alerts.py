"""Pruebas del contrato de alertas, sin servicios externos."""

import unittest
from datetime import datetime, timezone
from uuid import UUID

from app.alerts import AnomalyAlert


def valid_alert(**overrides):
    values = {
        "sensor_id": "sensor-lab",
        "source_ip": "172.19.0.66",
        "target_ip": "172.19.0.12",
        "observed_at": datetime(2026, 11, 2, 17, 0, 5, tzinfo=timezone.utc),
        "window_start": datetime(2026, 11, 2, 17, 0, tzinfo=timezone.utc),
        "window_end": datetime(2026, 11, 2, 17, 0, 10, tzinfo=timezone.utc),
        "features": {
            "dst_ports_distinct": 121,
            "dst_ips_distinct": 1,
            "syn_count": 121,
            "syn_ack_ratio": 121.0,
            "pkt_count": 121,
            "mean_pkt_size": 58.0,
        },
        "anomaly_score": 0.709,
    }
    values.update(overrides)
    return AnomalyAlert(**values)


class AlertContractTests(unittest.TestCase):
    def test_valid_alert_is_typed(self):
        alert = valid_alert()
        self.assertIsInstance(alert.alert_id, UUID)
        self.assertEqual(alert.source_ip, "172.19.0.66")
        self.assertEqual(alert.target_ip, "172.19.0.12")
        self.assertEqual(alert.features.syn_count, 121)

    def test_rejects_extra_fields(self):
        with self.assertRaises(ValueError):
            valid_alert(untrusted_command="docker rm -f backend")

    def test_rejects_invalid_score_and_features(self):
        for overrides in (
            {"anomaly_score": 1.1},
            {"anomaly_score": float("nan")},
            {"features": {**valid_alert().features.model_dump(), "pkt_count": -1}},
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    valid_alert(**overrides)

    def test_rejects_naive_or_inverted_window(self):
        with self.assertRaises(ValueError):
            valid_alert(
                observed_at=datetime(2026, 11, 2, 17, 0, 5),
            )
        with self.assertRaises(ValueError):
            valid_alert(
                window_end=datetime(2026, 11, 2, 16, 59, tzinfo=timezone.utc),
            )

    def test_rejects_non_ip_host(self):
        with self.assertRaises(ValueError):
            valid_alert(target_ip="backend")

    def test_rejects_coercible_strings(self):
        with self.assertRaises(ValueError):
            valid_alert(anomaly_score="0.9")
