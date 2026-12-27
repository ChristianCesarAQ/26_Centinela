import unittest

from app.auth.passwords import (
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_password,
)
from app.auth.sessions import hash_token


class PasswordTests(unittest.TestCase):
    def test_usa_argon2id(self):
        self.assertTrue(hash_password("una-clave-larga-123").startswith("$argon2id$"))

    def test_verifica_correcta_e_incorrecta(self):
        stored = hash_password("una-clave-larga-123")
        self.assertTrue(verify_password(stored, "una-clave-larga-123"))
        self.assertFalse(verify_password(stored, "otra-clave-larga-1"))
        self.assertFalse(needs_rehash(stored))

    def test_sin_hash_nunca_autentica(self):
        self.assertFalse(verify_password(None, "cualquier-cosa-larga"))

    def test_hash_invalido_no_autentica(self):
        self.assertFalse(verify_password("!", "una-clave-larga-123"))

    def test_longitud_minima(self):
        with self.assertRaises(ValueError):
            validate_password_strength("corta")


class TokenTests(unittest.TestCase):
    def test_hash_estable_de_64_hex(self):
        self.assertEqual(hash_token("abc"), hash_token("abc"))
        self.assertEqual(len(hash_token("abc")), 64)
        self.assertNotEqual(hash_token("abc"), "abc")


if __name__ == "__main__":
    unittest.main()
