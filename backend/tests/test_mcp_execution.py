"""Pruebas del ejecutor MCP sin tocar Docker ni la red"""

import unittest
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.mcp import (
    ActionExecutionError,
    CommandSigner,
    DryRunQuarantineExecutor,
    SignedCommandExecutor,
    quarantine_executor_from_env,
)
from unittest.mock import patch
from tests.test_mcp_contracts import command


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
