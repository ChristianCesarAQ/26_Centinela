"""Pruebas de la configuración, sin servicios externos."""

import io
import os
import unittest
from contextlib import redirect_stdout
from unittest import mock

from app import config
from app.agent.adapters import OpenAIChatModel
from app.alerts import HostKind, classify_host
from app.config import (
    AgentSettings,
    AuthSettings,
    BootstrapSettings,
    ContainmentSettings,
    DatabaseSettings,
    NetworkSettings,
)

SECRET = "valor-que-no-debe-mostrarse"


def environment(**values):
    return mock.patch.dict(os.environ, values, clear=True)


class DatabaseSettingsTests(unittest.TestCase):
    def test_url_encodes_reserved_characters(self):
        with environment(POSTGRES_PASSWORD="p@ss:w/rd", POSTGRES_HOST="db"):
            self.assertEqual(
                DatabaseSettings().url,
                "postgresql+psycopg://centinela:p%40ss%3Aw%2Frd@db:5432/centinela",
            )

    def test_password_is_required(self):
        for values in ({}, {"POSTGRES_PASSWORD": ""}):
            with self.subTest(values=values), environment(**values):
                with self.assertRaises(ValueError):
                    DatabaseSettings()


class DefaultsTests(unittest.TestCase):
    def test_defaults_are_the_restrictive_option(self):
        with environment():
            self.assertIsNone(ContainmentSettings().private_key_path)
            self.assertFalse(AuthSettings().allow_registration)
            self.assertIsNone(AuthSettings().sensor_api_key)

    def test_empty_variables_count_as_undefined(self):
        with environment(CONTAINMENT_URL="", SENSOR_API_KEY="", AGENT_TEMPERATURE=""):
            self.assertEqual(ContainmentSettings().url, "http://containment:8000")
            self.assertIsNone(AuthSettings().sensor_api_key)
            self.assertIsNone(AgentSettings().temperature)


class NetworkSettingsTests(unittest.TestCase):
    def test_configured_networks_replace_the_private_ranges(self):
        cases = (
            ({}, "192.168.1.20", HostKind.UNREGISTERED),
            ({}, "203.0.113.25", HostKind.EXTERNAL),
            ({"INTERNAL_NETWORKS": "203.0.113.0/24, 10.1.0.0/16"}, "203.0.113.25", "unregistered"),
            ({"INTERNAL_NETWORKS": "203.0.113.0/24, 10.1.0.0/16"}, "192.168.1.20", "external"),
        )
        for values, ip, expected in cases:
            with self.subTest(values=values, ip=ip), environment(**values):
                kind = classify_host(
                    ip,
                    registered=False,
                    protected=False,
                    internal_networks=NetworkSettings().internal_networks,
                )
                self.assertEqual(kind, expected)


class ValidationTests(unittest.TestCase):
    def test_invalid_values_are_rejected(self):
        cases = (
            (AuthSettings, {"AUTH_COOKIE_SECURE": "yes"}),
            (AuthSettings, {"AUTH_COOKIE_SECURE": "0"}),
            (NetworkSettings, {"INTERNAL_NETWORKS": "10.0.0.1/8"}),
            (NetworkSettings, {"INTERNAL_NETWORKS": "red-interna"}),
            (AuthSettings, {"AUTH_ALLOW_REGISTRATION": "quizas"}),
            (AuthSettings, {"AUTH_SESSION_TTL_HOURS": "169"}),
            (AuthSettings, {"SENSOR_API_KEY": "corta"}),
            (AgentSettings, {"AGENT_TIMEOUT_S": "0"}),
            (AgentSettings, {"AGENT_TIMEOUT_S": "inf"}),
        )
        for area, values in cases:
            with self.subTest(values=values), environment(**values):
                with self.assertRaises(ValueError):
                    area()

    def test_origins_must_be_https_outside_localhost(self):
        for origin in (
            "*",
            ",",
            "http://panel.example.com",
            "https://panel.example.com/ruta",
            "https://usuario:clave@panel.example.com",
            "https://panel.example.com:puerto",
        ):
            with self.subTest(origin=origin):
                with environment(AUTH_ALLOWED_ORIGINS=origin, AUTH_COOKIE_SECURE="true"):
                    with self.assertRaises(ValueError):
                        AuthSettings()

    def test_origins_are_a_comma_separated_list(self):
        value = "http://localhost:5173/, https://panel.example.com"
        with environment(AUTH_ALLOWED_ORIGINS=value, AUTH_COOKIE_SECURE="true"):
            self.assertEqual(
                AuthSettings().allowed_origins,
                ("http://localhost:5173", "https://panel.example.com"),
            )

    def test_secure_cookie_is_required_outside_localhost(self):
        with environment(AUTH_ALLOWED_ORIGINS="https://panel.example.com"):
            with self.assertRaisesRegex(ValueError, "AUTH_COOKIE_SECURE"):
                AuthSettings()


class SecretTests(unittest.TestCase):
    def test_errors_and_representations_hide_secrets(self):
        with environment(SENSOR_API_KEY=SECRET), self.assertRaises(ValueError) as caught:
            AuthSettings()
        self.assertNotIn(SECRET, str(caught.exception))
        values = {
            "POSTGRES_PASSWORD": SECRET,
            "OPENAI_API_KEY": SECRET,
            "BOOTSTRAP_ADMIN_PASSWORD": SECRET,
        }
        with environment(**values):
            for area in (DatabaseSettings, AgentSettings, BootstrapSettings):
                self.assertNotIn(SECRET, repr(area()))


class StartupCheckTests(unittest.TestCase):
    def test_every_error_is_reported_with_its_variable_and_without_its_value(self):
        with (
            environment(
                SENSOR_API_KEY=SECRET, AUTH_SESSION_TTL_HOURS="0", AUTH_COOKIE_SECURE=SECRET
            ),
            self.assertRaises(SystemExit) as caught,
        ):
            config.main()
        message = str(caught.exception)
        for name in (
            "POSTGRES_PASSWORD",
            "SENSOR_API_KEY",
            "AUTH_SESSION_TTL_HOURS",
            "AUTH_COOKIE_SECURE",
        ):
            self.assertIn(f"{name}:", message)
        self.assertNotIn(SECRET, message)

    def test_missing_optional_features_are_reported_without_stopping(self):
        output = io.StringIO()
        with environment(POSTGRES_PASSWORD="clave"), redirect_stdout(output):
            config.main()
        self.assertEqual(output.getvalue().count("Aviso:"), 3)


class ModelClientTests(unittest.TestCase):
    def test_empty_base_url_uses_the_official_endpoint(self):
        # El SDK interpretaría la cadena vacía del entorno como la dirección del servidor.
        with environment(AGENT_MODEL="modelo", OPENAI_API_KEY="clave", OPENAI_BASE_URL=""):
            model = OpenAIChatModel.from_env()
        self.assertEqual(model._client.base_url.host, "api.openai.com")


if __name__ == "__main__":
    unittest.main()
