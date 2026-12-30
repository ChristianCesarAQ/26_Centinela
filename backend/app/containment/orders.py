"""Emisión de las órdenes firmadas que ejecuta el servicio de contención.

Cada orden es un JWT firmado con ES256 (ECDSA P-256). El backend es el único que posee la
clave privada; el servicio las comprueba con la pública (``containment/orders.py``).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from app.config import ContainmentSettings

AUDIENCE = "centinela-containment"
# Basta para la entrega y sus reintentos. Pasado este plazo, una orden que no llegó ya no
# puede ejecutarse.
ORDER_VALIDITY = timedelta(minutes=1)


class OrderSigner:
    def __init__(
        self,
        private_key_pem: bytes,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        key = load_pem_private_key(private_key_pem, password=None)
        if not isinstance(key, ec.EllipticCurvePrivateKey) or key.curve.name != "secp256r1":
            raise ValueError("La clave de firma debe usar ECDSA P-256")
        self._key = key
        self._clock = clock

    @classmethod
    def from_env(cls) -> OrderSigner:
        path = ContainmentSettings().private_key_path
        if path is None:
            raise ValueError("Falta CONTAINMENT_PRIVATE_KEY_PATH")
        return cls(path.read_bytes())

    def isolate(self, containment_id: str, ip: str, ttl_min: int) -> str:
        return self._sign(op="isolate", containment=containment_id, ip=ip, ttl_min=ttl_min)

    def block(self, containment_id: str, ip: str, ttl_min: int) -> str:
        return self._sign(op="block", containment=containment_id, ip=ip, ttl_min=ttl_min)

    def keep(self, containment_id: str) -> str:
        return self._sign(op="keep", containment=containment_id)

    def release(self, containment_id: str) -> str:
        return self._sign(op="release", containment=containment_id)

    def _sign(self, **order) -> str:
        now = self._clock()
        claims = {"aud": AUDIENCE, "iat": now, "exp": now + ORDER_VALIDITY, **order}
        return jwt.encode(claims, self._key, algorithm="ES256")
