import os
import unittest
from unittest import mock

from app.auth.config import load_settings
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


class SettingsTests(unittest.TestCase):
    def test_sensor_key_corta_se_rechaza(self):
        with mock.patch.dict(os.environ, {"SENSOR_API_KEY": "corta"}):
            with self.assertRaises(ValueError):
                load_settings()

    def test_registro_apagado_por_defecto(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(load_settings().allow_registration)

    def test_bandera_invalida_falla(self):
        with mock.patch.dict(os.environ, {"AUTH_ALLOW_REGISTRATION": "quizas"}):
            with self.assertRaises(ValueError):
                load_settings()

    def test_callback_google_exige_ruta_y_https_fuera_de_localhost(self):
        with mock.patch.dict(
            os.environ,
            {
                "GOOGLE_REDIRECT_URI": "http://example.com/auth/google/callback",
            },
        ):
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                load_settings()

        with mock.patch.dict(
            os.environ,
            {
                "GOOGLE_REDIRECT_URI": "http://localhost:8000/other",
            },
        ):
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                load_settings()

    def test_cookie_secure_es_obligatorio_fuera_de_localhost(self):
        with mock.patch.dict(
            os.environ,
            {
                "AUTH_ALLOWED_ORIGINS": "https://panel.example.com",
                "AUTH_COOKIE_SECURE": "false",
            },
        ):
            with self.assertRaisesRegex(ValueError, "AUTH_COOKIE_SECURE"):
                load_settings()


class TokenTests(unittest.TestCase):
    def test_hash_estable_de_64_hex(self):
        self.assertEqual(hash_token("abc"), hash_token("abc"))
        self.assertEqual(len(hash_token("abc")), 64)
        self.assertNotEqual(hash_token("abc"), "abc")


if __name__ == "__main__":
    unittest.main()
