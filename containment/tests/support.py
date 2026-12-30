"""Dobles y utilidades comunes a las pruebas."""

from datetime import UTC, datetime, timedelta

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
HOST = "172.30.0.12"
ID = "a" * 43


def key_pair():
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return private, public


PRIVATE_KEY, PUBLIC_KEY = key_pair()


def sign(key=PRIVATE_KEY, algorithm="ES256", without=(), **claims):
    now = datetime.now(UTC)
    claims = {
        "aud": "centinela-containment",
        "iat": now,
        "exp": now + timedelta(minutes=1),
        "op": "isolate",
        "containment": ID,
        "ip": HOST,
        "ttl_min": 30,
        **claims,
    }
    return jwt.encode(
        {name: value for name, value in claims.items() if name not in without},
        key,
        algorithm=algorithm,
    )


class FakeDocker:
    """Reproduce las operaciones de Docker que utiliza el servicio.

    ``failing`` contiene las que fallan, como ``connect vlan-quarantine``; ``ignored``, las
    que Docker acepta sin aplicar.
    """

    def __init__(self, networks, container_id="abc123", failing=(), ignored=()):
        self.networks = {name: {"IPAddress": ip} for name, ip in networks.items()}
        self.container_id = container_id
        self.failing = set(failing)
        self.ignored = set(ignored)
        self.calls = []

    def containers(self, all=False, filters=None):
        if "list" in self.failing:
            raise ConnectionError("sin conexión")
        if filters and filters["id"] != self.container_id:
            return []
        return [{"Id": self.container_id, "NetworkSettings": {"Networks": dict(self.networks)}}]

    def disconnect_container_from_network(self, container, network):
        if network not in self.networks:
            raise RuntimeError(f"el contenedor no está conectado a {network}")
        if self._apply(f"disconnect {network}"):
            del self.networks[network]

    def connect_container_to_network(self, container, network, ipv4_address=None):
        if self._apply(f"connect {network}"):
            self.networks[network] = {"IPAddress": ipv4_address or "172.20.0.5"}

    def _apply(self, call):
        if call in self.failing:
            raise RuntimeError("fallo simulado")
        self.calls.append(call)
        return call not in self.ignored
