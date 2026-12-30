"""Verificación de las órdenes firmadas.

Una orden es un JWT firmado con ES256 (ECDSA P-256). El servicio solo dispone de la clave
pública: puede comprobar órdenes, pero no emitirlas.
"""

from __future__ import annotations

from ipaddress import ip_address
from typing import Annotated, Literal

import jwt
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

AUDIENCE = "centinela-containment"
# Límite propio: se aplica aunque el emisor autorice un plazo mayor.
MAX_TTL_MIN = 30


class InvalidOrder(ValueError):
    """La orden no es auténtica, no está vigente o su contenido no es válido."""


class _Order(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    # Identifica la contención durante toda su vida: mantenerla o liberarla solo puede
    # afectar a la que se indica, nunca a una posterior del mismo equipo.
    containment: str = Field(min_length=32, max_length=64)


class _StartOrder(_Order):
    ip: Annotated[str, AfterValidator(lambda value: str(ip_address(value)))]
    ttl_min: int = Field(gt=0, le=MAX_TTL_MIN)


class IsolateOrder(_StartOrder):
    """Aísla un equipo de la red propia."""

    op: Literal["isolate"]


class BlockOrder(_StartOrder):
    """Bloquea una dirección externa en el firewall."""

    op: Literal["block"]


class KeepOrder(_Order):
    op: Literal["keep"]


class ReleaseOrder(_Order):
    op: Literal["release"]


StartOrder = IsolateOrder | BlockOrder
Order = StartOrder | KeepOrder | ReleaseOrder
_ORDER = TypeAdapter(Annotated[Order, Field(discriminator="op")])


class OrderVerifier:
    def __init__(self, public_key_pem: bytes) -> None:
        self._key = public_key_pem

    def verify(self, token: str) -> Order:
        try:
            # El algoritmo se fija aquí: aceptar el que declara la orden permitiría
            # presentar una sin firma.
            claims = jwt.decode(
                token,
                self._key,
                algorithms=["ES256"],
                audience=AUDIENCE,
                options={"require": ["aud", "iat", "exp"]},
            )
        except jwt.PyJWTError as error:
            raise InvalidOrder(f"Orden no válida ({type(error).__name__})") from error
        for claim in ("aud", "iat", "exp"):
            del claims[claim]
        try:
            return _ORDER.validate_python(claims)
        except ValidationError as error:
            raise InvalidOrder("El contenido de la orden no es válido") from error
