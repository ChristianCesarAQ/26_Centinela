"""Pruebas de la ingesta HTTP de alertas, sin base de datos ni modelo."""

import json
import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api import ingest
from app.api.sensor_server import sensor_app
from app.auth.dependencies import require_sensor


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
        dependency_overrides = sensor_app.dependency_overrides.copy()
        sensor_app.dependency_overrides[require_sensor] = lambda: None

        def restore_dependency_overrides():
            sensor_app.dependency_overrides.clear()
            sensor_app.dependency_overrides.update(dependency_overrides)

        self.addCleanup(restore_dependency_overrides)
        patcher = mock.patch.object(
            ingest, "get_engine", side_effect=OperationalError("SELECT 1", {}, Exception())
        )
        self.get_engine = patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(sensor_app)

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
            "/alerts", content=json.dumps(payload(untrusted_command=secret))
        )
        self.assertNotIn(secret, response.text)


class SensorAuthenticationTests(unittest.TestCase):
    KEY = "clave-de-sensor-exclusiva-para-pruebas"

    def _post(self, configured, headers):
        with (
            mock.patch.dict(os.environ, {"SENSOR_API_KEY": configured}),
            mock.patch.object(ingest, "get_engine") as get_engine,
        ):
            response = TestClient(sensor_app).post(
                "/alerts", content=json.dumps(payload()), headers=headers
            )
        get_engine.assert_not_called()
        return response.status_code

    def test_missing_or_wrong_key_is_rejected(self):
        for headers in ({}, {"X-Sensor-Key": "otra-clave"}):
            with self.subTest(headers=headers):
                self.assertEqual(self._post(self.KEY, headers), 401)

    def test_unconfigured_key_never_grants_access(self):
        for headers in ({}, {"X-Sensor-Key": ""}, {"X-Sensor-Key": self.KEY}):
            with self.subTest(headers=headers):
                self.assertEqual(self._post("", headers), 503)


if __name__ == "__main__":
    unittest.main()
