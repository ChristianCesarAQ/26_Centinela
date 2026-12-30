"""Pruebas del generador de claves de firma."""

import contextlib
import io
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import jwt

from app.containment.keygen import PRIVATE_KEY_FILE, PUBLIC_KEY_FILE, main, write_key_pair
from app.containment.orders import AUDIENCE, OrderSigner


class KeygenTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name) / "secrets"

    def read_pair(self):
        return (
            (self.directory / PRIVATE_KEY_FILE).read_bytes(),
            (self.directory / PUBLIC_KEY_FILE).read_bytes(),
        )

    def assert_pair_matches(self):
        """El servicio debe poder comprobar con la pública lo que firma el backend."""
        path = str(self.directory / PRIVATE_KEY_FILE)
        with patch.dict(os.environ, {"CONTAINMENT_PRIVATE_KEY_PATH": path}):
            order = OrderSigner.from_env().release("n" * 43)
        jwt.decode(order, self.read_pair()[1], algorithms=["ES256"], audience=AUDIENCE)

    def test_generated_pair_signs_and_verifies_orders(self):
        self.assertTrue(write_key_pair(self.directory))
        self.assert_pair_matches()

    def test_existing_pair_is_kept(self):
        write_key_pair(self.directory)
        before = self.read_pair()
        self.assertFalse(write_key_pair(self.directory))
        self.assertEqual(self.read_pair(), before)

    def test_force_replaces_pair(self):
        write_key_pair(self.directory)
        before = self.read_pair()
        self.assertTrue(write_key_pair(self.directory, force=True))
        self.assertNotEqual(self.read_pair()[0], before[0])
        self.assert_pair_matches()

    def test_incomplete_pair_is_not_overwritten(self):
        self.directory.mkdir()
        (self.directory / PUBLIC_KEY_FILE).write_bytes(b"clave anterior")
        with self.assertRaises(FileExistsError):
            write_key_pair(self.directory)
        self.assertFalse((self.directory / PRIVATE_KEY_FILE).exists())
        self.assertEqual((self.directory / PUBLIC_KEY_FILE).read_bytes(), b"clave anterior")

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
