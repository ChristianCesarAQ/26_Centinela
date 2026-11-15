"""Pruebas del generador de claves MCP (python -m app.mcp.keygen)."""

import contextlib
import io
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from app.mcp import ActionCommand, ActionCommandType, CommandSigner
from app.mcp.keygen import PRIVATE_KEY_FILE, PUBLIC_KEY_FILE, main, write_key_pair


NOW = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)


def command():
    return ActionCommand(
        action_type=ActionCommandType.QUARANTINE_HOST,
        decision_id=1,
        alert_id=uuid4(),
        target_host_id=1,
        target_ip="172.30.0.12",
        ttl_min=30,
        nonce="n" * 32,
        issued_at=NOW,
        expires_at=NOW + timedelta(minutes=30),
    )


class MCPKeygenTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name) / "secrets"

    def read_pair(self):
        return (
            (self.directory / PRIVATE_KEY_FILE).read_bytes(),
            (self.directory / PUBLIC_KEY_FILE).read_bytes(),
        )

    def test_generated_pair_is_loaded_by_backend_and_verifier(self):
        self.assertTrue(write_key_pair(self.directory))
        paths = {
            "MCP_PRIVATE_KEY_PATH": str(self.directory / PRIVATE_KEY_FILE),
            "MCP_PUBLIC_KEY_PATH": str(self.directory / PUBLIC_KEY_FILE),
        }
        with patch.dict(os.environ, paths):
            signer = CommandSigner.from_env()
        signed = signer.sign(command())
        # El servidor MCP verifica solo con la clave pública.
        verifier = CommandSigner(public_key_pem=self.read_pair()[1])
        self.assertEqual(verifier.verify(signed), signed.command)

    def test_existing_pair_is_kept(self):
        write_key_pair(self.directory)
        before = self.read_pair()
        self.assertFalse(write_key_pair(self.directory))
        self.assertEqual(self.read_pair(), before)

    def test_force_replaces_pair(self):
        write_key_pair(self.directory)
        before = self.read_pair()
        self.assertTrue(write_key_pair(self.directory, force=True))
        private_pem, public_pem = self.read_pair()
        self.assertNotEqual(private_pem, before[0])
        signer = CommandSigner(private_key_pem=private_pem, public_key_pem=public_pem)
        signed = signer.sign(command())
        self.assertEqual(signer.verify(signed), signed.command)

    def test_incomplete_pair_is_not_overwritten(self):
        self.directory.mkdir()
        (self.directory / PUBLIC_KEY_FILE).write_bytes(b"clave anterior")
        with self.assertRaises(FileExistsError):
            write_key_pair(self.directory)
        self.assertFalse((self.directory / PRIVATE_KEY_FILE).exists())
        self.assertEqual(
            (self.directory / PUBLIC_KEY_FILE).read_bytes(), b"clave anterior")

    @unittest.skipUnless(os.name == "posix", "requiere permisos POSIX")
    def test_private_key_is_readable_only_by_owner(self):
        write_key_pair(self.directory)
        mode = (self.directory / PRIVATE_KEY_FILE).stat().st_mode
        self.assertEqual(mode & 0o077, 0)

    def test_main_never_prints_private_key(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main([str(self.directory)])
        self.assertIn(PRIVATE_KEY_FILE, output.getvalue())
        self.assertNotIn("PRIVATE KEY", output.getvalue())

    def test_main_exits_with_error_for_incomplete_pair(self):
        self.directory.mkdir()
        (self.directory / PRIVATE_KEY_FILE).write_bytes(b"clave anterior")
        with self.assertRaises(SystemExit) as raised:
            main([str(self.directory)])
        self.assertIn("incompleto", str(raised.exception.code))


if __name__ == "__main__":
    unittest.main()
