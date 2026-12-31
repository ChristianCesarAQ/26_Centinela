"""Dobles y utilidades comunes a las pruebas."""

import json
import sys
import threading
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address, ip_network
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from inventory import Limits

# En el repositorio está junto a containment/; en el contenedor de pruebas, montado en /firewall.
sys.path.append(str(Path(__file__).resolve().parents[2] / "firewall"))

import firewall

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
HOST = "172.30.0.12"
OUTSIDER = "203.0.113.66"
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


class FakeNftables:
    """Reproduce las órdenes de nft que utiliza el firewall; ``failing``, las que fallan."""

    def __init__(self):
        self.blocked = set()
        self.failing = set()

    def __call__(self, *arguments, rules=None):
        operation = arguments[0]
        if operation in self.failing:
            raise RuntimeError("fallo simulado")
        if operation == "-j":
            version = int(arguments[-1][-1])
            elements = [ip for ip in self.blocked if ip_address(ip).version == version]
            return json.dumps({"nftables": [{"set": {"elem": elements} if elements else {}}]})
        ip = arguments[-1].strip("{} ")
        (self.blocked.add if operation == "add" else self.blocked.remove)(ip)
        return ""


def start_firewall(test, path):
    """Ejecuta el control real del firewall, con nftables simulado."""
    nftables = FakeNftables()
    handler = type(
        "Handler",
        (firewall.Handler,),
        {"blocklist": firewall.Blocklist(nftables), "log_message": lambda *_: None},
    )
    server = firewall.serve(path, handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return nftables


def limits(*registered, protected=()):
    return Limits(
        registered=frozenset(map(ip_address, (*registered, *protected))),
        protected=frozenset(map(ip_address, protected)),
        internal=(ip_network("172.16.0.0/12"), ip_network("10.0.0.0/8")),
    )
