"""Pruebas de la ejecución de comandos y de la cuarentena, sin Docker."""

import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from docker.errors import DockerException, NotFound

from app.mcp import (
    ActionExecutionError,
    CommandSigner,
    DockerQuarantineExecutor,
    DryRunQuarantineExecutor,
    SignedCommandExecutor,
    quarantine_executor_from_env,
)
from tests.test_mcp_contracts import command


class FakeNetwork:
    """Red simulada que, como Docker, rechaza desconectar un contenedor ajeno."""

    def __init__(self, name, attached, fail_connect=False, ignore_connect=False):
        self.name = name
        self.attached = attached
        self.fail_connect = fail_connect
        self.ignore_connect = ignore_connect
        self.calls = []

    def connect(self, container, **kwargs):
        if self.fail_connect:
            raise RuntimeError("fallo simulado")
        self.calls.append(("connect", kwargs))
        if not self.ignore_connect:
            self.attached[self.name] = {"IPAddress": kwargs.get("ipv4_address", "172.20.0.5")}

    def disconnect(self, container):
        if self.name not in self.attached:
            raise RuntimeError(f"el contenedor no está conectado a {self.name}")
        self.calls.append(("disconnect", {}))
        del self.attached[self.name]


class FakeDocker:
    def __init__(
        self,
        container_network,
        quarantine_fails=False,
        corporate_fails=False,
        quarantine_ignored=False,
    ):
        self.attached = dict(container_network)
        self.corporate = FakeNetwork("vlan-corp", self.attached, fail_connect=corporate_fails)
        self.quarantine = FakeNetwork(
            "vlan-quarantine",
            self.attached,
            fail_connect=quarantine_fails,
            ignore_connect=quarantine_ignored,
        )
        networks = {"vlan-corp": self.corporate, "vlan-quarantine": self.quarantine}
        container = SimpleNamespace(id="abc123", attrs={})

        def reload():  # reproduce el SDK: attrs solo se actualiza al recargar
            container.attrs = {"NetworkSettings": {"Networks": dict(self.attached)}}

        container.reload = reload
        reload()

        def get(container_id):
            if container_id != container.id:
                raise NotFound("no existe")
            return container

        self.networks = SimpleNamespace(get=networks.__getitem__)
        self.containers = SimpleNamespace(list=lambda: [container], get=get)


class DockerQuarantineExecutorTests(unittest.TestCase):
    """El host recupera en vlan-corp la dirección que le asigna el inventario."""

    def test_release_reconnects_with_inventory_ip(self):
        client = FakeDocker({"vlan-quarantine": {"IPAddress": "172.20.0.5"}})
        DockerQuarantineExecutor(client).release_host("172.30.0.12", "abc123")
        self.assertEqual(client.corporate.calls, [("connect", {"ipv4_address": "172.30.0.12"})])

    def test_release_is_idempotent_when_host_is_already_in_corporate_network(self):
        client = FakeDocker({"vlan-corp": {"IPAddress": "172.30.0.12"}})
        result = DockerQuarantineExecutor(client).release_host("172.30.0.12", "abc123")
        self.assertIn("released=true", result)
        self.assertEqual(client.corporate.calls, [])
        self.assertEqual(client.quarantine.calls, [])

    def test_release_detaches_quarantine_if_both_networks_are_attached(self):
        client = FakeDocker(
            {
                "vlan-corp": {"IPAddress": "172.30.0.12"},
                "vlan-quarantine": {"IPAddress": "172.20.0.5"},
            }
        )
        DockerQuarantineExecutor(client).release_host("172.30.0.12", "abc123")
        self.assertEqual(client.quarantine.calls, [("disconnect", {})])
        self.assertEqual(client.corporate.calls, [])

    def test_failed_quarantine_restores_inventory_ip(self):
        client = FakeDocker({"vlan-corp": {"IPAddress": "172.30.0.12"}}, quarantine_fails=True)
        with self.assertRaises(ActionExecutionError):
            DockerQuarantineExecutor(client).quarantine_host("172.30.0.12", 30)
        self.assertEqual(
            client.corporate.calls,
            [
                ("disconnect", {}),
                ("connect", {"ipv4_address": "172.30.0.12"}),
            ],
        )
        self.assertEqual(client.attached, {"vlan-corp": {"IPAddress": "172.30.0.12"}})

    def test_quarantine_leaves_host_only_in_quarantine(self):
        client = FakeDocker({"vlan-corp": {"IPAddress": "172.30.0.12"}})
        result = DockerQuarantineExecutor(client).quarantine_host("172.30.0.12", 30)
        self.assertIn("container=abc123", result)
        self.assertEqual(set(client.attached), {"vlan-quarantine"})

    def test_quarantine_not_applied_by_docker_is_an_error(self):
        client = FakeDocker({"vlan-corp": {"IPAddress": "172.30.0.12"}}, quarantine_ignored=True)
        with self.assertRaises(ActionExecutionError):
            DockerQuarantineExecutor(client).quarantine_host("172.30.0.12", 30)
        self.assertEqual(client.attached, {"vlan-corp": {"IPAddress": "172.30.0.12"}})

    def test_host_with_other_networks_is_rejected_untouched(self):
        networks = {
            "vlan-corp": {"IPAddress": "172.30.0.12"},
            "vlan-mgmt": {"IPAddress": "172.21.0.4"},
        }
        client = FakeDocker(networks)
        with self.assertRaisesRegex(ActionExecutionError, "vlan-mgmt"):
            DockerQuarantineExecutor(client).quarantine_host("172.30.0.12", 30)
        self.assertEqual(client.attached, networks)

    def test_failed_release_keeps_host_in_quarantine(self):
        client = FakeDocker({"vlan-quarantine": {"IPAddress": "172.20.0.5"}}, corporate_fails=True)
        with self.assertRaises(ActionExecutionError):
            DockerQuarantineExecutor(client).release_host("172.30.0.12", "abc123")
        self.assertEqual(set(client.attached), {"vlan-quarantine"})

    def test_release_recovers_host_without_networks(self):
        client = FakeDocker({})
        DockerQuarantineExecutor(client).release_host("172.30.0.12", "abc123")
        self.assertEqual(client.attached, {"vlan-corp": {"IPAddress": "172.30.0.12"}})

    def test_simulated_containment_needs_no_docker_changes(self):
        client = FakeDocker({"vlan-corp": {"IPAddress": "172.30.0.12"}})
        DockerQuarantineExecutor(client).release_host("172.30.0.12")
        self.assertEqual(client.corporate.calls + client.quarantine.calls, [])

    def test_isolation_reflects_the_real_network(self):
        corporate = {"vlan-corp": {"IPAddress": "172.30.0.12"}}
        quarantine = {"vlan-quarantine": {"IPAddress": "172.20.0.5"}}
        cases = (
            ("en cuarentena", quarantine, "abc123", True),
            ("sin redes", {}, "abc123", True),
            ("devuelto a mano", corporate, "abc123", False),
            ("en ambas redes", corporate | quarantine, "abc123", False),
            ("contenedor recreado", corporate, "anterior", False),
            ("contención simulada", corporate, None, False),
        )
        for name, networks, container_id, expected in cases:
            with self.subTest(name):
                executor = DockerQuarantineExecutor(FakeDocker(networks))
                self.assertIs(executor.is_isolated(container_id), expected)

    def test_unreachable_docker_does_not_mean_the_host_is_free(self):
        client = FakeDocker({})
        client.containers.get = Mock(side_effect=DockerException("sin conexión"))
        with self.assertRaises(ActionExecutionError):
            DockerQuarantineExecutor(client).is_isolated("abc123")


class MCPExecutionTests(unittest.TestCase):
    def setUp(self):
        private_key = ec.generate_private_key(ec.SECP256R1())
        private_pem = private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        self.signer = CommandSigner(private_key_pem=private_pem)
        self.now = datetime(2026, 11, 5, 12, 0, tzinfo=UTC)

    def test_valid_signed_command_uses_only_allowed_adapter(self):
        signed = self.signer.sign(
            command(
                issued_at=self.now - timedelta(minutes=1),
                expires_at=self.now + timedelta(minutes=29),
            )
        )
        result = SignedCommandExecutor(
            self.signer,
            DryRunQuarantineExecutor(),
            clock=lambda: self.now,
        ).execute(signed)
        self.assertIn("dry_run", result.result)

    def test_dry_run_can_release_a_host(self):
        result = DryRunQuarantineExecutor().release_host("172.19.0.6")
        self.assertIn("release_host", result)

    def test_dry_run_does_not_claim_to_release_an_isolated_container(self):
        with self.assertRaises(ActionExecutionError):
            DryRunQuarantineExecutor().release_host("172.19.0.6", "abc123")

    def test_expired_command_is_rejected_before_execution(self):
        signed = self.signer.sign(
            command(
                issued_at=self.now - timedelta(minutes=31),
                expires_at=self.now - timedelta(minutes=1),
            )
        )
        with self.assertRaises(ActionExecutionError):
            SignedCommandExecutor(
                self.signer,
                DryRunQuarantineExecutor(),
                clock=lambda: self.now,
            ).execute(signed)

    def test_future_command_is_rejected(self):
        signed = self.signer.sign(
            command(
                issued_at=self.now + timedelta(minutes=1),
                expires_at=self.now + timedelta(minutes=31),
            )
        )
        with self.assertRaises(ActionExecutionError):
            SignedCommandExecutor(
                self.signer,
                DryRunQuarantineExecutor(),
                clock=lambda: self.now,
            ).execute(signed)

    def test_dry_run_is_the_safe_default(self):
        with patch.dict("os.environ", {}, clear=True):
            connect = Mock()
            self.assertIsInstance(
                quarantine_executor_from_env(connect),
                DryRunQuarantineExecutor,
            )
        connect.assert_not_called()

    def test_real_executor_requires_explicit_opt_in(self):
        with patch.dict("os.environ", {"MCP_DRY_RUN": "false"}):
            executor = quarantine_executor_from_env(object)
        self.assertIsInstance(executor, DockerQuarantineExecutor)

    def test_invalid_dry_run_value_fails_closed(self):
        with patch.dict("os.environ", {"MCP_DRY_RUN": "yes"}):
            with self.assertRaises(ValueError):
                quarantine_executor_from_env(object)

    def test_unreachable_docker_is_reported_as_configuration_error(self):
        with (
            patch.dict("os.environ", {"MCP_DRY_RUN": "false"}),
            patch("docker.from_env", side_effect=DockerException("sin conexión")),
            self.assertRaisesRegex(ValueError, "Docker no está disponible"),
        ):
            quarantine_executor_from_env()


if __name__ == "__main__":
    unittest.main()
