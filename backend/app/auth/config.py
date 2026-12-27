"""Configuración de autenticación, leída del entorno y validada de forma estricta.

Las combinaciones inseguras se rechazan en lugar de corregirse en silencio, para que
un error de despliegue sea visible desde el principio.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlsplit

COOKIE_NAME = "centinela_session"
MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15
MIN_SENSOR_KEY_LENGTH = 32


def _flag(name: str, default: bool) -> bool:
    """Interpreta un booleano; un valor ambiguo es un error, no un ``false`` implícito."""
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


def load_settings() -> AuthSettings:
    """Lee y valida la configuración; lanza ``ValueError`` si no es segura.

    HTTP solo se admite en la máquina local. Fuera de ella se exigen orígenes HTTPS y
    cookies ``Secure``, ya que la sesión viajaría en claro.
    """
    try:
        ttl = int(os.environ.get("AUTH_SESSION_TTL_HOURS", "").strip() or "8")
    except ValueError as error:
        raise ValueError("AUTH_SESSION_TTL_HOURS debe ser un entero") from error
    if not 1 <= ttl <= 168:
        raise ValueError("AUTH_SESSION_TTL_HOURS debe estar entre 1 y 168")

    origins = tuple(
        origin.strip().rstrip("/")
        for origin in os.environ.get("AUTH_ALLOWED_ORIGINS", "http://localhost:5173").split(",")
        if origin.strip()
    )
    if not origins:
        raise ValueError("AUTH_ALLOWED_ORIGINS debe incluir al menos un origen")
    for origin in origins:
        try:
            parsed_origin = urlsplit(origin)
            origin_host = parsed_origin.hostname
            _ = parsed_origin.port
        except ValueError as error:
            raise ValueError("AUTH_ALLOWED_ORIGINS contiene una URL no válida") from error
        local_http = parsed_origin.scheme == "http" and origin_host in (
            "localhost",
            "127.0.0.1",
            "::1",
        )
        if (
            origin == "*"
            or (parsed_origin.scheme != "https" and not local_http)
            or not origin_host
            or parsed_origin.username is not None
            or parsed_origin.password is not None
            or parsed_origin.path
            or parsed_origin.query
            or parsed_origin.fragment
        ):
            raise ValueError(
                "AUTH_ALLOWED_ORIGINS debe contener orígenes HTTPS "
                "(HTTP solo en localhost), sin rutas ni comodines"
            )
    sensor_key = _optional("SENSOR_API_KEY")
    if sensor_key is not None and len(sensor_key) < MIN_SENSOR_KEY_LENGTH:
        raise ValueError(f"SENSOR_API_KEY debe tener al menos {MIN_SENSOR_KEY_LENGTH} caracteres")

    cookie_secure = _flag("AUTH_COOKIE_SECURE", False)
    if not cookie_secure and any(
        urlsplit(origin).hostname not in ("localhost", "127.0.0.1", "::1") for origin in origins
    ):
        raise ValueError("AUTH_COOKIE_SECURE debe ser true cuando el panel no usa localhost")

    return AuthSettings(
        cookie_secure=cookie_secure,
        session_ttl_hours=ttl,
        allowed_origins=origins,
        allow_registration=_flag("AUTH_ALLOW_REGISTRATION", False),
        sensor_api_key=sensor_key,
    )
