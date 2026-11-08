"""Pruebas de contratos y autenticidad de comandos MCP."""

import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import ValidationError

from app.mcp import (
    ActionCommand,
    ActionCommandType,
    CommandSigner,
    InvalidCommandSignature,
)


NOW = datetime(2026, 11, 4, 23, 0, tzinfo=timezone.utc)


def command(**overrides):
    values = {
        "action_type": ActionCommandType.QUARANTINE_HOST,
        "decision_id": 7,
        "alert_id": uuid4(),
        "target_host_id": 12,
        "target_ip": "172.19.0.6",
        "ttl_min": 30,
        "nonce": "a" * 32,
        "issued_at": NOW,
        "expires_at": NOW + timedelta(minutes=30),
    }
    values.update(overrides)
    return ActionCommand(**values)


class MCPContractTests(unittest.TestCase):
    def setUp(self):
        private_key = ec.generate_private_key(ec.SECP256R1())
        self.private_key_pem = private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        self.public_key_pem = private_key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        self.signer = CommandSigner(
            private_key_pem=self.private_key_pem,
            public_key_pem=self.public_key_pem,
        )

    def test_signed_command_verifies(self):
        signed = self.signer.sign(command())
        self.assertEqual(self.signer.verify(signed), signed.command)

    def test_modified_command_is_rejected(self):
        signed = self.signer.sign(command())
        modified = signed.model_copy(
            update={"command": signed.command.model_copy(update={"target_ip": "172.19.0.7"})}
        )
        with self.assertRaises(InvalidCommandSignature):
            self.signer.verify(modified)

    def test_modified_signature_is_rejected(self):
        signed = self.signer.sign(command())
        modified = signed.model_copy(update={"signature": "x" * len(signed.signature)})
        with self.assertRaises(InvalidCommandSignature):
            self.signer.verify(modified)

    def test_invalid_target_and_expiry_are_rejected(self):
        cases = (
            {"target_ip": "backend"},
            {"expires_at": NOW},
            {"ttl_min": 31},
            {"decision_id": 0},
            {"nonce": "short"},
        )
        for overrides in cases:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValidationError):
                    command(**overrides)

    def test_signing_requires_a_key(self):
        with self.assertRaises(ValueError):
            CommandSigner()

    def test_verifier_can_use_public_key_only(self):
        signed = self.signer.sign(command())
        verifier = CommandSigner(public_key_pem=self.public_key_pem)
        self.assertEqual(verifier.verify(signed), signed.command)

    def test_signer_can_load_public_key_from_environment_path(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "mcp-public.pem"
            path.write_bytes(self.public_key_pem)
            original = command()
            signed = self.signer.sign(original)
            with patch.dict(
                "os.environ",
                {"MCP_PUBLIC_KEY_PATH": str(path), "MCP_PRIVATE_KEY_PATH": ""},
                clear=False,
            ):
                verifier = CommandSigner.from_env()
            self.assertEqual(verifier.verify(signed), original)


if __name__ == "__main__":
    unittest.main()
