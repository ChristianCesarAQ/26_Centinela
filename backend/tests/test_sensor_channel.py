"""Pruebas del canal cifrado entre el sensor y la API, con el código real de ambos."""

import socket
import ssl
import sys
import unittest
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography import x509
from fastapi.testclient import TestClient

from app import main
from app.api.sensor_server import SensorServer
from app.tls import (
    API_CERTIFICATE_FILE,
    API_KEY_FILE,
    API_VALIDITY,
    CA_CERTIFICATE_FILE,
    CA_KEY_FILE,
    RENEWAL_MARGIN,
    ensure_certificates,
)

sys.path.append(str(Path(__file__).resolve().parents[2] / "sensor"))

from transport import tls_context


class SecretsTestCase(unittest.TestCase):
    def setUp(self):
        self.directory = self._directory()

    def _directory(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return Path(temporary.name)


class ChannelTests(SecretsTestCase):
    def _serve(self, **options):
        ensure_certificates(self.directory, **options)
        server = SensorServer(
            self.directory / API_CERTIFICATE_FILE,
            self.directory / API_KEY_FILE,
            host="127.0.0.1",
            port=0,
        )
        server.start()
        self.addCleanup(server.stop)
        return server

    def _request(self, server, path="/alerts", authority=None, method="POST"):
        """Estado HTTP que recibe el sensor; un fallo de TLS se propaga."""
        url = f"https://localhost:{server.port}"
        context = tls_context(url, (authority or self.directory) / CA_CERTIFICATE_FILE)
        request = urllib.request.Request(url + path, data=b"{}", method=method)
        try:
            with urllib.request.urlopen(request, timeout=5, context=context) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code

    def _assert_untrusted(self, server, reason, **options):
        with self.assertRaises(urllib.error.URLError) as raised:
            self._request(server, **options)
        self.assertIsInstance(raised.exception.reason, ssl.SSLCertVerificationError)
        self.assertIn(reason, str(raised.exception.reason))

    def test_sensor_reaches_only_the_alert_route(self):
        server = self._serve()
        # Sin credencial la ruta rechaza la petición, pero el canal ya está establecido.
        self.assertIn(self._request(server), (401, 503))
        for path in ("/hosts", "/auth/login", "/health", "/docs", "/openapi.json"):
            self.assertEqual(self._request(server, path), 404)

    def test_panel_port_does_not_receive_alerts(self):
        self.assertEqual(TestClient(main.app).post("/alerts", json={}).status_code, 405)

    def test_certificate_from_another_authority_is_rejected(self):
        other = self._directory()
        ensure_certificates(other)
        self._assert_untrusted(self._serve(), "certificate verify failed", authority=other)

    def test_expired_certificate_is_rejected(self):
        issued = datetime.now(UTC) - API_VALIDITY - timedelta(days=1)
        self._assert_untrusted(self._serve(now=issued), "expired")

    def test_certificate_for_another_name_is_rejected(self):
        self._assert_untrusted(self._serve(names=["otro.example"]), "Hostname mismatch")

    def test_older_protocols_are_rejected_by_both_ends(self):
        server = self._serve()
        old = ssl.create_default_context(cafile=self.directory / CA_CERTIFICATE_FILE)
        old.maximum_version = ssl.TLSVersion.TLSv1_2
        with (
            socket.create_connection(("127.0.0.1", server.port), 5) as raw,
            self.assertRaises(ssl.SSLError),
        ):
            old.wrap_socket(raw, server_hostname="localhost").recv(1)
        context = tls_context("https://localhost", self.directory / CA_CERTIFICATE_FILE)
        self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_3)

    def test_sensor_refuses_an_unencrypted_address(self):
        ensure_certificates(self.directory)
        with self.assertRaisesRegex(ValueError, "https://"):
            tls_context("http://localhost:8000", self.directory / CA_CERTIFICATE_FILE)

    def test_server_that_cannot_listen_prevents_the_startup(self):
        server = self._serve()
        second = SensorServer(
            self.directory / API_CERTIFICATE_FILE,
            self.directory / API_KEY_FILE,
            host="127.0.0.1",
            port=server.port,
        )
        with self.assertRaises(RuntimeError):
            second.start()


class CertificateTests(SecretsTestCase):
    def _read(self, name):
        return (self.directory / name).read_bytes()

    def test_valid_certificate_is_kept(self):
        self.assertTrue(ensure_certificates(self.directory))
        before = self._read(API_CERTIFICATE_FILE)
        self.assertFalse(ensure_certificates(self.directory))
        self.assertEqual(self._read(API_CERTIFICATE_FILE), before)

    def test_renewal_keeps_the_authority_and_the_names(self):
        ensure_certificates(self.directory, ["api.example", "10.0.0.5"])
        authority = self._read(CA_CERTIFICATE_FILE)
        near_expiry = datetime.now(UTC) + API_VALIDITY - RENEWAL_MARGIN
        self.assertTrue(ensure_certificates(self.directory, now=near_expiry))
        self.assertEqual(self._read(CA_CERTIFICATE_FILE), authority)
        renewed = x509.load_pem_x509_certificate(self._read(API_CERTIFICATE_FILE))
        names = renewed.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        self.assertEqual({str(name.value) for name in names}, {"api.example", "10.0.0.5"})

    def test_incomplete_authority_is_not_replaced(self):
        ensure_certificates(self.directory)
        (self.directory / CA_KEY_FILE).unlink()
        with self.assertRaises(FileExistsError):
            ensure_certificates(self.directory)

    def test_private_keys_are_readable_only_by_their_owner(self):
        ensure_certificates(self.directory)
        for name in (CA_KEY_FILE, API_KEY_FILE):
            self.assertEqual((self.directory / name).stat().st_mode & 0o077, 0)


if __name__ == "__main__":
    unittest.main()
