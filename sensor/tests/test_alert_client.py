"""Pruebas de la entrega de alertas contra un servidor HTTP local.

El cifrado se comprueba junto con el backend, en backend/tests/test_sensor_channel.py.
"""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import alert_client
from alert_client import AlertClient

VECTOR = {
    "dst_ports_distinct": 121,
    "dst_ips_distinct": 1,
    "failed_connections": 121,
    "syn_count": 121,
    "syn_ack_ratio": 121.0,
    "pkt_count": 121,
    "mean_pkt_size": 58.0,
}


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.spool_dir = Path(directory.name)
        self.status = 202
        self.received = []
        test = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                test.received.append((json.loads(body), self.headers["X-Sensor-Key"]))
                self.send_response(test.status)
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        patcher = mock.patch.object(alert_client, "_log")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _client(self):
        url = f"http://127.0.0.1:{self.server.server_port}"
        return AlertClient(None, url, "sensor-test", "clave", self.spool_dir)

    def _send(self, client, *targets):
        for target in targets:
            client.send("172.30.0.66", target, VECTOR, 0.9)

    def _pending(self):
        return len(list(self.spool_dir.iterdir()))

    def _targets(self):
        return [payload["target_ip"] for payload, _ in self.received]

    def test_alert_is_delivered_with_its_credential_and_removed(self):
        client = self._client()
        self._send(client, "172.30.0.11")
        self.assertTrue(client.deliver_pending())
        payload, key = self.received[0]
        self.assertEqual(payload["sensor_id"], "sensor-test")
        self.assertEqual(payload["features"], VECTOR)
        self.assertEqual(key, "clave")
        self.assertEqual(self._pending(), 0)

    def test_alerts_are_kept_and_delivered_in_order_after_a_restart(self):
        self.status = 503
        client = self._client()
        self._send(client, "172.30.0.11", "172.30.0.12")
        self.assertFalse(client.deliver_pending())
        self.assertEqual(self._pending(), 2)

        self.status = 202
        self.received.clear()
        self.assertTrue(self._client().deliver_pending())
        self.assertEqual(self._targets(), ["172.30.0.11", "172.30.0.12"])
        self.assertEqual(self._pending(), 0)

    def test_unreachable_backend_keeps_the_alert(self):
        client = AlertClient(None, "http://127.0.0.1:1", "sensor-test", "clave", self.spool_dir)
        self._send(client, "172.30.0.11")
        self.assertFalse(client.deliver_pending())
        self.assertEqual(self._pending(), 1)

    def test_wrong_credential_does_not_discard_alerts(self):
        self.status = 401
        client = self._client()
        self._send(client, "172.30.0.11")
        self.assertFalse(client.deliver_pending())
        self.assertEqual(self._pending(), 1)

    def test_rejected_or_duplicate_alert_does_not_block_the_rest(self):
        for status in (409, 422):
            with self.subTest(status=status):
                self.status = status
                self.received.clear()
                client = self._client()
                self._send(client, "172.30.0.11", "172.30.0.12")
                self.assertTrue(client.deliver_pending())
                self.assertEqual(len(self.received), 2)
                self.assertEqual(self._pending(), 0)

    def test_pending_alerts_are_limited(self):
        with mock.patch.object(alert_client, "MAX_PENDING", 2):
            client = self._client()
        self._send(client, "172.30.0.11", "172.30.0.12", "172.30.0.13")
        self.assertEqual(self._pending(), 2)

    def test_storage_failure_does_not_stop_the_capture(self):
        client = self._client()
        with mock.patch.object(client._spool, "add", side_effect=OSError("disco lleno")):
            self._send(client, "172.30.0.11")


if __name__ == "__main__":
    unittest.main()
