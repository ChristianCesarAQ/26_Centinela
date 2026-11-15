"""Pruebas del ejecutor MCP sin tocar Docker ni la red"""

import unittest
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from types import SimpleNamespace

from app.mcp import (
    ActionExecutionError,
    CommandSigner,
    DockerQuarantineExecutor,
    DryRunQuarantineExecutor,
    SignedCommandExecutor,
    quarantine_executor_from_env,
)
from unittest.mock import patch
from tests.test_mcp_contracts import command


class FakeNetwork:
    def __init__(self, fail_connect=False):
        self.fail_connect = fail_connect
        self.calls = []

    def connect(self, container, **kwargs):
        if self.fail_connect:
            raise RuntimeError("fallo simulado")
        self.calls.append(("connect", kwargs))

    def disconnect(self, container):
        self.calls.append(("disconnect", {}))


class FakeDocker:
    def __init__(self, container_network, quarantine_fails=False):
        self.corporate = FakeNetwork()
        self.quarantine = FakeNetwork(fail_connect=quarantine_fails)
        networks = {"vlan-corp": self.corporate, "vlan-quarantine": self.quarantine}
        container = SimpleNamespace(
            id="abc123",
            attrs={"NetworkSettings": {"Networks": container_network}},
        )
        self.networks = SimpleNamespace(get=networks.__getitem__)
        self.containers = SimpleNamespace(
            list=lambda: [container], get=lambda container_id: container)


class DockerQuarantineExecutorTests(unittest.TestCase):
    """El host debe volver a vlan-corp con la IP fija que registra el inventario."""

    def test_release_reconnects_with_inventory_ip(self):
        client = FakeDocker({"vlan-quarantine": {"IPAddress": "172.20.0.5"}})
        DockerQuarantineExecutor(client).release_host("172.30.0.12", "abc123")
        self.assertEqual(
            client.corporate.calls, [("connect", {"ipv4_address": "172.30.0.12"})])

    def test_release_is_idempotent_when_host_is_already_in_corporate_network(self):
        client = FakeDocker({"vlan-corp": {"IPAddress": "172.30.0.12"}})
        result = DockerQuarantineExecutor(client).release_host(
            "172.30.0.12", "abc123")
        self.assertIn("released=true", result)
        self.assertEqual(client.corporate.calls, [])
        self.assertEqual(client.quarantine.calls, [])

    def test_release_detaches_quarantine_if_both_networks_are_attached(self):
        client = FakeDocker({
            "vlan-corp": {"IPAddress": "172.30.0.12"},
            "vlan-quarantine": {"IPAddress": "172.20.0.5"},
        })
        DockerQuarantineExecutor(client).release_host(
            "172.30.0.12", "abc123")
        self.assertEqual(client.quarantine.calls, [("disconnect", {})])
        self.assertEqual(client.corporate.calls, [])

    def test_failed_quarantine_restores_inventory_ip(self):
        client = FakeDocker(
            {"vlan-corp": {"IPAddress": "172.30.0.12"}}, quarantine_fails=True)
        with self.assertRaises(ActionExecutionError):
            DockerQuarantineExecutor(client).quarantine_host("172.30.0.12", 30)
        self.assertEqual(client.corporate.calls, [
            ("disconnect", {}),
            ("connect", {"ipv4_address": "172.30.0.12"}),
        ])


class MCPExecutionTests(unittest.TestCase):
    def setUp(self):
        private_key = ec.generate_private_key(ec.SECP256R1())
        private_pem = private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        self.signer = CommandSigner(private_key_pem=private_pem)
        self.now = datetime(2026, 11, 5, 12, 0, tzinfo=timezone.utc)

    def test_valid_signed_command_uses_only_allowed_adapter(self):
        signed = self.signer.sign(command(
            issued_at=self.now - timedelta(minutes=1),
            expires_at=self.now + timedelta(minutes=29),
        ))
        result = SignedCommandExecutor(
            self.signer,
            DryRunQuarantineExecutor(),
            clock=lambda: self.now,
        ).execute(signed)
        self.assertIn("dry_run", result.result)

    def test_dry_run_can_release_a_host(self):
        result = DryRunQuarantineExecutor().release_host("172.19.0.6")
        self.assertIn("release_host", result)

    def test_expired_command_is_rejected_before_execution(self):
        signed = self.signer.sign(command(
            issued_at=self.now - timedelta(minutes=31),
            expires_at=self.now - timedelta(minutes=1),
        ))
        with self.assertRaises(ActionExecutionError):
            SignedCommandExecutor(
                self.signer,
                DryRunQuarantineExecutor(),
                clock=lambda: self.now,
            ).execute(signed)

    def test_future_command_is_rejected(self):
        signed = self.signer.sign(command(
            issued_at=self.now + timedelta(minutes=1),
            expires_at=self.now + timedelta(minutes=31),
        ))
        with self.assertRaises(ActionExecutionError):
            SignedCommandExecutor(
                self.signer,
                DryRunQuarantineExecutor(),
                clock=lambda: self.now,
            ).execute(signed)

    def test_dry_run_is_the_safe_default(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertIsInstance(
                quarantine_executor_from_env(object()),
                DryRunQuarantineExecutor,
            )

    def test_real_executor_requires_explicit_opt_in(self):
        with patch.dict("os.environ", {"MCP_DRY_RUN": "false"}):
            executor = quarantine_executor_from_env(object())
        self.assertNotIsInstance(executor, DryRunQuarantineExecutor)

    def test_invalid_dry_run_value_fails_closed(self):
        with patch.dict("os.environ", {"MCP_DRY_RUN": "yes"}):
            with self.assertRaises(ValueError):
                quarantine_executor_from_env(object())

    def test_real_executor_requires_docker_client(self):
        with patch.dict("os.environ", {"MCP_DRY_RUN": "false"}):
            with self.assertRaises(ValueError):
                quarantine_executor_from_env(None)


if __name__ == "__main__":
    unittest.main()
