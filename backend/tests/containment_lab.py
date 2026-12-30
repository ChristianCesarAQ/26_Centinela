"""Servicio de contención real, ejecutado en el propio proceso y con la red simulada.

Las pruebas atraviesan el contrato completo entre ambos servicios: firma, HTTP y estados.
"""

import sys
from ipaddress import ip_address
from pathlib import Path

import httpx2
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app.config import NetworkSettings
from app.containment import ContainmentClient, ContainmentGateway, OrderSigner

sys.path.append(str(Path(__file__).resolve().parents[2] / "containment"))

import api
import inventory
import mechanism
import registry
import service
import witness
from orders import OrderVerifier

HOSTS = ("172.31.0.66", "172.31.5.1", "172.31.5.2")


class FakeNetwork:
    """Red simulada; ``failing`` provoca fallos y ``isolated`` contiene los equipos aislados."""

    def __init__(self, failing):
        self.failing = failing
        self.isolated = set()

    def locate(self, ip):
        return f"contenedor-{ip}"

    def isolate(self, target, ip):
        self._check()
        self.isolated.add(target)

    def release(self, target, ip):
        self._check()
        self.isolated.discard(target)

    def is_isolated(self, target):
        return target in self.isolated

    def _check(self):
        if self.failing:
            raise mechanism.MechanismError("Docker no disponible")


class ContainmentLab:
    """``outage`` simula cortes: la orden no llega (``down``) o se pierde la respuesta (``mute``)."""

    def __init__(self, *, simulate=False, failing=False, outage=None, hosts=HOSTS):
        key = ec.generate_private_key(ec.SECP256R1())
        self.outage = outage
        self.network = FakeNetwork(failing)
        self.perimeter = FakeNetwork(failing)
        self.service = service.ContainmentService(
            registry.Registry(":memory:"),
            {"isolate": self.network, "block": self.perimeter},
            inventory.Limits(
                registered=frozenset(map(ip_address, hosts)),
                protected=frozenset(),
                internal=NetworkSettings().internal_networks,
            ),
            simulate=simulate,
        )
        self._witness = witness.Witness(":memory:")
        self._verifier = OrderVerifier(
            key.public_key().public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
        )
        signer = OrderSigner(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        self.gateway = ContainmentGateway(signer, ContainmentClient(self))
        self.orders = 0

    def request(self, method, path, **options):
        if self.outage == "down":
            raise httpx2.ConnectError("conexión rechazada")
        self.orders += method == "POST"
        api.app.state.service, api.app.state.verifier = self.service, self._verifier
        api.app.state.witness = self._witness
        response = TestClient(api.app).request(method, path, **options)
        if self.outage == "mute":
            raise httpx2.ReadTimeout("sin respuesta")
        return response
