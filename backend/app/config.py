"""Configuración del backend, leída del entorno y validada por área.

Cada área se carga por separado para que un proceso solo exija lo que utiliza. Un valor
no válido es siempre un error: nunca se sustituye por el valor por defecto.
``python -m app.config`` valida el conjunto antes de iniciar el servicio.
"""

from __future__ import annotations

from ipaddress import IPv4Network, IPv6Network, ip_network
from pathlib import Path
from typing import Annotated
from urllib.parse import quote, urlsplit

from pydantic import (
    BeforeValidator,
    Field,
    SecretStr,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


def _strict_flag(value: object) -> bool:
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().casefold()
    if normalized not in ("true", "false"):
        raise ValueError("debe ser exactamente true o false")
    return normalized == "true"


# Pydantic también admite "yes", "0" u "off". Se rechazan porque estas opciones deciden cómo
# se protege una sesión y no deben depender de una interpretación.
Flag = Annotated[bool, BeforeValidator(_strict_flag)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _area(prefix: str) -> SettingsConfigDict:
    return SettingsConfigDict(
        env_prefix=prefix,
        # Compose transmite como cadena vacía las variables sin valor de .env.
        env_ignore_empty=True,
        frozen=True,
        # Los errores llegan a los registros y podrían contener una credencial.
        hide_input_in_errors=True,
    )


class DatabaseSettings(BaseSettings):
    model_config = _area("POSTGRES_")

    user: str = "centinela"
    password: SecretStr
    db: str = "centinela"
    host: str = "localhost"
    port: int = Field(default=5432, ge=1, le=65535)

    @property
    def url(self) -> str:
        """URL de SQLAlchemy; codifica los valores que pueden incluir caracteres reservados."""
        password = quote(self.password.get_secret_value(), safe="")
        return (
            f"postgresql+psycopg://{quote(self.user, safe='')}:{password}"
            f"@{self.host}:{self.port}/{quote(self.db, safe='')}"
        )


class AgentSettings(BaseSettings):
    model_config = _area("AGENT_")

    model: Text | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    timeout_s: float = Field(default=30, gt=0, allow_inf_nan=False)
    max_retries: int = Field(default=1, ge=0)
    api_key: SecretStr | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    base_url: Text = Field(default="https://api.openai.com/v1", validation_alias="OPENAI_BASE_URL")

    @property
    def enabled(self) -> bool:
        return self.model is not None and self.api_key is not None

    @property
    def max_duration_s(self) -> float:
        return self.timeout_s * (self.max_retries + 1)


class ContainmentSettings(BaseSettings):
    model_config = _area("CONTAINMENT_")

    url: Text = "http://containment:8000"
    private_key_path: Path | None = None


class SensorServerSettings(BaseSettings):
    model_config = _area("API_")

    certificate_path: Path = Path("/run/secrets/api-certificate.pem")
    private_key_path: Path = Path("/run/secrets/api-private-key.pem")


class NetworkSettings(BaseSettings):
    model_config = _area("")

    # Direcciones que se consideran propias aunque no figuren en el inventario. Por
    # defecto, las reservadas para redes privadas (RFC 1918 y RFC 4193).
    internal_networks: Annotated[tuple[IPv4Network | IPv6Network, ...], NoDecode] = tuple(
        ip_network(value) for value in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
    )

    @field_validator("internal_networks", mode="before")
    @classmethod
    def _split_networks(cls, value: object) -> object:
        if isinstance(value, str):
            return tuple(item.strip() for item in value.split(",") if item.strip())
        return value


class AuthSettings(BaseSettings):
    model_config = _area("AUTH_")

    cookie_secure: Flag = False
    session_ttl_hours: int = Field(default=8, ge=1, le=168)
    # NoDecode: la lista se expresa separada por comas, no en JSON.
    allowed_origins: Annotated[tuple[str, ...], NoDecode] = ("http://localhost:5173",)
    allow_registration: Flag = False
    sensor_api_key: SecretStr | None = Field(
        default=None, min_length=32, validation_alias="SENSOR_API_KEY"
    )

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return tuple(item.strip().rstrip("/") for item in value.split(",") if item.strip())
        return value

    @field_validator("allowed_origins")
    @classmethod
    def _check_origins(cls, origins: tuple[str, ...]) -> tuple[str, ...]:
        if not origins:
            raise ValueError("debe incluir al menos un origen")
        for origin in origins:
            parsed = urlsplit(origin)
            secure = parsed.scheme == "https" or (
                parsed.scheme == "http" and parsed.hostname in LOCAL_HOSTS
            )
            # La comparación descarta rutas, consultas y fragmentos. Leer el puerto lanza
            # ValueError si no es válido.
            is_origin = origin == f"{parsed.scheme}://{parsed.netloc}" and "@" not in parsed.netloc
            if not secure or not parsed.hostname or not is_origin or parsed.port == 0:
                raise ValueError(
                    "debe contener orígenes HTTPS (HTTP solo en localhost), sin rutas ni comodines"
                )
        return origins

    @model_validator(mode="after")
    def _require_secure_cookie(self) -> AuthSettings:
        remote = any(urlsplit(item).hostname not in LOCAL_HOSTS for item in self.allowed_origins)
        if remote and not self.cookie_secure:
            raise ValueError("AUTH_COOKIE_SECURE debe ser true cuando el panel no usa localhost")
        return self


class BootstrapSettings(BaseSettings):
    model_config = _area("BOOTSTRAP_ADMIN_")

    email: Text | None = None
    password: SecretStr | None = None


class RagSettings(BaseSettings):
    model_config = _area("RAG_")

    # Lo fija el Dockerfile, que incorpora ese mismo modelo a la imagen.
    model: Text | None = None


AREAS: tuple[type[BaseSettings], ...] = (
    DatabaseSettings,
    AgentSettings,
    ContainmentSettings,
    SensorServerSettings,
    NetworkSettings,
    AuthSettings,
    BootstrapSettings,
    RagSettings,
)


def find_errors() -> list[str]:
    """Reúne los errores de todas las áreas, sin incluir los valores recibidos."""
    errors = []
    for area in AREAS:
        try:
            area()
        except ValidationError as error:
            for item in error.errors(include_input=False, include_url=False):
                name = str(item["loc"][0]) if item["loc"] else ""
                if name and not name.isupper():
                    name = f"{area.model_config['env_prefix']}{name}".upper()
                message = item["msg"].removeprefix("Value error, ")
                errors.append(f"{name}: {message}" if name else message)
    return errors


def find_gaps() -> list[str]:
    """Funciones que quedarán deshabilitadas por falta de configuración."""
    gaps = []
    if AuthSettings().sensor_api_key is None:
        gaps.append("SENSOR_API_KEY no definida: se rechazarán las alertas del sensor")
    if not AgentSettings().enabled:
        gaps.append(
            "AGENT_MODEL u OPENAI_API_KEY no definidas: las alertas se resolverán solo con "
            "reglas y requerirán revisión humana"
        )
    path = ContainmentSettings().private_key_path
    if path is None or not path.is_file():
        gaps.append("Falta la clave de firma (scripts/setup.sh): no se ejecutarán contenciones")
    return gaps


def main() -> None:
    errors = find_errors()
    if errors:
        raise SystemExit("Configuración no válida:\n" + "\n".join(f"  - {e}" for e in errors))
    for gap in find_gaps():
        print(f"Aviso: {gap}")


if __name__ == "__main__":
    main()
