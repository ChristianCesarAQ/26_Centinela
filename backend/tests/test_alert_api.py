"""Pruebas de la ingesta HTTP de alertas, sin base de datos ni modelo."""

import json
import unittest
from unittest import mock

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app import main


def payload(**overrides):
    values = {
        "sensor_id": "sensor-lab",
        "source_ip": "172.30.0.66",
        "target_ip": "172.30.0.12",
        "observed_at": "2026-11-08T12:00:05Z",
        "window_start": "2026-11-08T12:00:00Z",
        "window_end": "2026-11-08T12:00:10Z",
        "features": {
            "dst_ports_distinct": 121,
            "dst_ips_distinct": 1,
            "syn_count": 121,
            "syn_ack_ratio": 121.0,
            "pkt_count": 121,
            "mean_pkt_size": 58.0,
        },
        "anomaly_score": 0.9,
    }
    values.update(overrides)
    return values


class AlertEndpointTests(unittest.TestCase):
    def setUp(self):
        dependency_overrides = main.app.dependency_overrides.copy()
        main.app.dependency_overrides[main.require_sensor] = lambda: None

        def restore_dependency_overrides():
            main.app.dependency_overrides.clear()
            main.app.dependency_overrides.update(dependency_overrides)

        self.addCleanup(restore_dependency_overrides)
        patcher = mock.patch.object(
            main, "get_engine", side_effect=OperationalError("SELECT 1", {}, Exception()))
        self.get_engine = patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(main.app)

    def test_iso_dates_in_json_pass_the_contract(self):
        # Superar la validación conduce a la base de datos, aquí no disponible.
        response = self.client.post("/alerts", content=json.dumps(payload()))
        self.assertEqual(response.status_code, 503)
        self.get_engine.assert_called_once()

    def test_invalid_alerts_are_rejected_before_the_database(self):
        for body in (
            json.dumps(payload(untrusted_command="docker rm -f backend")),
            json.dumps(payload(anomaly_score="0.9")),
            json.dumps(payload(observed_at="2026-11-08T12:00:05")),
            "{no es json",
            "",
        ):
            with self.subTest(body=body[:40]):
                response = self.client.post("/alerts", content=body)
                self.assertEqual(response.status_code, 422)
        self.get_engine.assert_not_called()

    def test_validation_errors_do_not_echo_the_input(self):
        secret = "docker rm -f backend"
        response = self.client.post(
            "/alerts", content=json.dumps(payload(untrusted_command=secret)))
        self.assertNotIn(secret, response.text)


if __name__ == "__main__":
    unittest.main()
