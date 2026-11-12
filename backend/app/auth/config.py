"""Configuración de autenticación: siempre desde el entorno, nunca en el código."""

from __future__ import annotations

import os
from dataclasses import dataclass

COOKIE_NAME = "centinela_session"
MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15
MIN_SENSOR_KEY_LENGTH = 32


def _flag(name: str, default: bool) -> bool:
    """Solo acepta 'true' o 'false' (como MCP_DRY_RUN: ante la duda, falla)."""
    raw = os.environ.get(name, "").strip().casefold()
    if raw == "":
        return default
    if raw in ("true", "false"):
        return raw == "true"
    raise ValueError(f"{name} debe ser 'true' o 'false'")


def _optional(name: str) -> str | None:
    return os.environ.get(name, "").strip() or None


@dataclass(frozen=True)
class AuthSettings:
    cookie_secure: bool
    session_ttl_hours: int
    allowed_origins: tuple[str, ...]
    allow_registration: bool
    sensor_api_key: str | None
    google_client_id: str | None
    google_client_secret: str | None
    google_redirect_uri: str | None

    @property
    def google_configured(self) -> bool:
        return all((self.google_client_id, self.google_client_secret,
                    self.google_redirect_uri))


def load_settings() -> AuthSettings:
    try:
        ttl = int(os.environ.get("AUTH_SESSION_TTL_HOURS", "").strip() or "8")
    except ValueError as error:
        raise ValueError("AUTH_SESSION_TTL_HOURS debe ser un entero") from error
    if not 1 <= ttl <= 168:
        raise ValueError("AUTH_SESSION_TTL_HOURS debe estar entre 1 y 168")

    origins = tuple(
        origin.strip().rstrip("/")
        for origin in os.environ.get(
            "AUTH_ALLOWED_ORIGINS", "http://localhost:5173").split(",")
        if origin.strip()
    )
    sensor_key = _optional("SENSOR_API_KEY")
    if sensor_key is not None and len(sensor_key) < MIN_SENSOR_KEY_LENGTH:
        raise ValueError(
            f"SENSOR_API_KEY debe tener al menos {MIN_SENSOR_KEY_LENGTH} caracteres")

    return AuthSettings(
        cookie_secure=_flag("AUTH_COOKIE_SECURE", False),
        session_ttl_hours=ttl,
        allowed_origins=origins,
        allow_registration=_flag("AUTH_ALLOW_REGISTRATION", False),
        sensor_api_key=sensor_key,
        google_client_id=_optional("GOOGLE_CLIENT_ID"),
        google_client_secret=_optional("GOOGLE_CLIENT_SECRET"),
        google_redirect_uri=_optional("GOOGLE_REDIRECT_URI"),
    )