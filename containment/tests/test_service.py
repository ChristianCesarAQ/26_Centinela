"""Pruebas del ciclo de vida de las contenciones."""

import json
import logging
import sqlite3
import unittest
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from fastapi.testclient import TestClient
from pydantic import ValidationError

import api
from inventory import load_limits
from mechanism import DockerNetworks, MechanismError
from orders import BlockOrder, IsolateOrder, KeepOrder, ReleaseOrder
from perimeter import PerimeterFirewall
from registry import Registry, State
from service import ContainmentService, OrderRejected, UnknownContainment
from support import (
    HOST,
    ID,
    NOW,
    OUTSIDER,
    PUBLIC_KEY,
    FakeDocker,
    key_pair,
    limits,
    sign,
    start_firewall,
)

logging.disable(logging.CRITICAL)  # los fallos provocados son parte de las pruebas

OTHER_ID = "b" * 43
CORPORATE = {"vlan-corp": HOST}


def isolate(containment=ID, ip=HOST, ttl_min=30):
    return IsolateOrder(op="isolate", containment=containment, ip=ip, ttl_min=ttl_min)


def block(containment=ID, ip=OUTSIDER, ttl_min=30):
    return BlockOrder(op="block", containment=containment, ip=ip, ttl_min=ttl_min)


def release(containment=ID):
    return ReleaseOrder(op="release", containment=containment)


def keep(containment=ID):
    return KeepOrder(op="keep", containment=containment)


class ServiceTestCase(unittest.TestCase):
    def setUp(self):
        self.now = NOW
        self.docker = FakeDocker(CORPORATE)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "containments.db"
        self.socket = Path(temp.name) / "control.sock"
        self.firewall = start_firewall(self, self.socket)
        self.service = self.start()

    def start(self, simulate=False):
        """Inicia el servicio sobre el mismo registro, como tras un reinicio."""
        registry = Registry(self.path)
        self.addCleanup(registry.close)
        return ContainmentService(
            registry,
            {
                "isolate": DockerNetworks(lambda: self.docker, "vlan-corp", "vlan-quarantine"),
                "block": PerimeterFirewall(self.socket),
            },
            limits(HOST, "172.30.0.13", protected=("172.30.0.2",)),
            simulate=simulate,
            clock=lambda: self.now,
        )

    def assert_isolated(self):
        self.assertEqual(set(self.docker.networks), {"vlan-quarantine"})

    def assert_free(self):
        self.assertEqual(self.docker.networks, {"vlan-corp": {"IPAddress": HOST}})


class OrderTests(ServiceTestCase):
    def test_host_is_isolated_and_released(self):
        isolated = self.service.apply(isolate())
        self.assertEqual(isolated.state, State.ISOLATED)
        self.assertEqual(isolated.expires_at, NOW + timedelta(minutes=30))
        self.assert_isolated()
        self.assertEqual(self.service.apply(release()).state, State.RELEASED)
        self.assert_free()

    def test_protected_or_unregistered_host_is_rejected(self):
        with self.assertRaises(OrderRejected):
            self.service.apply(isolate(ip="172.30.0.2"))
        self.assertEqual(self.docker.calls, [])

    def test_repeated_order_is_not_executed_again(self):
        first = self.service.apply(isolate())
        self.assertEqual(self.service.apply(isolate()), first)
        self.service.apply(release())
        calls = list(self.docker.calls)
        self.assertEqual(self.service.apply(isolate()).state, State.RELEASED)
        self.assertEqual(self.docker.calls, calls)
        self.assert_free()

    def test_identifier_cannot_be_reused_for_another_host(self):
        self.service.apply(isolate())
        with self.assertRaises(OrderRejected):
            self.service.apply(isolate(ip="172.30.0.13"))

    def test_isolated_host_does_not_admit_a_second_containment(self):
        self.service.apply(isolate())
        with self.assertRaises(OrderRejected):
            self.service.apply(isolate(OTHER_ID))

    def test_old_release_does_not_affect_a_later_containment(self):
        self.service.apply(isolate())
        self.service.apply(release())
        self.service.apply(isolate(OTHER_ID))
        self.service.apply(release())
        self.assert_isolated()

    def test_unknown_containment_is_an_error(self):
        for order in (release(), keep()):
            with self.assertRaises(UnknownContainment):
                self.service.apply(order)

    def test_failed_isolation_is_recorded_and_leaves_the_host_in_its_network(self):
        self.docker.failing = {"connect vlan-quarantine"}
        result = self.service.apply(isolate())
        self.assertEqual(result.state, State.FAILED)
        self.assertIsNotNone(result.error)
        self.assert_free()

    def test_failed_release_can_be_repeated(self):
        self.service.apply(isolate())
        self.docker.failing = {"connect vlan-corp"}
        with self.assertRaises(MechanismError):
            self.service.apply(release())
        self.assertIsNotNone(self.service.get(ID).error)
        self.assert_isolated()
        self.docker.failing = set()
        self.assertEqual(self.service.apply(release()).state, State.RELEASED)
        self.assertIsNone(self.service.get(ID).error)


class BlockTests(ServiceTestCase):
    def test_external_address_is_blocked_and_unblocked(self):
        self.assertEqual(self.service.apply(block()).state, State.ISOLATED)
        self.assertEqual(self.firewall.blocked, {OUTSIDER})
        self.now += timedelta(minutes=30)
        self.service.review()
        self.assertEqual(self.service.get(ID).state, State.EXPIRED)
        self.assertEqual(self.firewall.blocked, set())
        self.assertEqual(self.docker.calls, [])

    def test_own_network_is_never_blocked(self):
        for ip in (HOST, "172.30.0.2", "10.1.2.3", "127.0.0.1", "169.254.1.1", "224.0.0.1", "::1"):
            with self.subTest(ip), self.assertRaises(OrderRejected):
                self.service.apply(block(ip=ip))
        self.assertEqual(self.firewall.blocked, set())

    def test_external_address_is_never_isolated(self):
        with self.assertRaises(OrderRejected):
            self.service.apply(isolate(ip=OUTSIDER))

    def test_failed_block_leaves_no_rule(self):
        self.firewall.failing = {"add"}
        self.assertEqual(self.service.apply(block()).state, State.FAILED)
        self.assertEqual(self.firewall.blocked, set())

    def test_unreachable_firewall_does_not_close_the_block(self):
        self.service.apply(block())
        self.socket.unlink()
        self.service.review()
        self.assertEqual(self.service.get(ID).state, State.ISOLATED)
        with self.assertRaises(MechanismError):
            self.service.apply(release())

    def test_block_lost_when_the_firewall_restarts_is_closed(self):
        self.service.apply(block())
        self.firewall.blocked.clear()
        self.service.review()
        self.assertEqual(self.service.get(ID).state, State.LOST)

    def test_registry_created_before_blocks_is_still_valid(self):
        self.service.apply(isolate())
        with sqlite3.connect(self.path) as registry:
            registry.execute("ALTER TABLE containments DROP COLUMN kind")
        service = self.start()
        self.assertEqual(service.get(ID).kind, "isolate")
        self.assertEqual(service.apply(release()).state, State.RELEASED)
        self.assert_free()


class ReviewTests(ServiceTestCase):
    def test_expired_containment_is_released(self):
        self.service.apply(isolate(ttl_min=5))
        self.now += timedelta(minutes=4, seconds=59)
        self.service.review()
        self.assert_isolated()
        self.now += timedelta(seconds=1)
        self.service.review()
        self.assertEqual(self.service.get(ID).state, State.EXPIRED)
        self.assert_free()

    def test_expiry_survives_a_restart(self):
        self.service.apply(isolate())
        self.now += timedelta(hours=1)
        self.start().review()
        self.assert_free()

    def test_kept_containment_does_not_expire(self):
        self.service.apply(isolate())
        self.assertIsNone(self.service.apply(keep()).expires_at)
        self.now += timedelta(days=1)
        self.service.review()
        self.assert_isolated()

    def test_failed_expiry_is_retried(self):
        self.service.apply(isolate())
        self.now += timedelta(hours=1)
        self.docker.failing = {"connect vlan-corp"}
        self.service.review()
        self.assertEqual(self.service.get(ID).state, State.ISOLATED)
        self.docker.failing = set()
        self.service.review()
        self.assertEqual(self.service.get(ID).state, State.EXPIRED)

    def test_host_that_returned_by_other_means_is_closed(self):
        self.service.apply(isolate())
        self.docker.networks = {"vlan-corp": {"IPAddress": HOST}}
        self.service.review()
        self.assertEqual(self.service.get(ID).state, State.LOST)

    def test_unreachable_docker_does_not_close_a_containment(self):
        self.service.apply(isolate())
        self.docker.failing = {"list"}
        self.service.review()
        self.assertEqual(self.service.get(ID).state, State.ISOLATED)

    def test_interrupted_isolation_is_resolved_after_a_restart(self):
        # KeyboardInterrupt atraviesa los controles de error, igual que un cierre del proceso.
        cases = (
            ("disconnect_container_from_network", State.FAILED),  # no llegó a salir de su red
            ("connect_container_to_network", State.ISOLATED),  # ya no tiene comunicación
        )
        for number, (operation, expected) in enumerate(cases):
            with self.subTest(operation):
                self.docker.networks = {"vlan-corp": {"IPAddress": HOST}}
                order = isolate(str(number) * 43)
                with (
                    mock.patch.object(self.docker, operation, side_effect=KeyboardInterrupt),
                    self.assertRaises(KeyboardInterrupt),
                ):
                    self.service.apply(order)
                service = self.start()
                service.review()
                self.assertEqual(service.get(order.containment).state, expected)


class SimulationTests(ServiceTestCase):
    def test_simulation_never_uses_docker(self):
        self.docker.failing = {"list"}
        service = self.start(simulate=True)
        self.assertTrue(service.apply(isolate()).simulated)
        self.now += timedelta(hours=1)
        service.review()
        self.assertEqual(service.get(ID).state, State.EXPIRED)
        self.assertEqual(self.docker.calls, [])

    def test_real_containment_is_released_after_switching_to_simulation(self):
        self.service.apply(isolate())
        self.now += timedelta(hours=1)
        self.start(simulate=True).review()
        self.assert_free()


class InventoryTests(unittest.TestCase):
    def load(self, *hosts):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "inventory.json"
            path.write_text(json.dumps({"hosts": hosts, "sensors": []}))
            return load_limits(path, ())

    def test_only_unprotected_hosts_can_be_isolated(self):
        gateway = {"ip": "172.30.0.1", "hostname": "gateway", "protected": True}
        client = {"ip": HOST, "hostname": "client-b"}
        loaded = self.load(gateway, client)
        self.assertTrue(loaded.can_isolate(HOST))
        self.assertFalse(loaded.can_isolate(gateway["ip"]))

    def test_misspelled_protection_is_an_error(self):
        for entry in ({"protcted": True}, {"protected": "true"}):
            with self.subTest(entry), self.assertRaises(ValidationError):
                self.load({"ip": HOST, "hostname": "servidor", **entry})


class ApiTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / "public.pem").write_bytes(PUBLIC_KEY)
        hosts = [
            {"ip": HOST, "hostname": "client-b"},
            {"ip": "172.30.0.2", "hostname": "backend", "protected": True},
        ]
        (root / "inventory.json").write_text(json.dumps({"hosts": hosts}))
        self.docker = FakeDocker(CORPORATE)
        environment = {
            "CONTAINMENT_DRY_RUN": "false",
            "CONTAINMENT_PUBLIC_KEY_PATH": str(root / "public.pem"),
            "CONTAINMENT_INVENTORY_PATH": str(root / "inventory.json"),
            "CONTAINMENT_REGISTRY_PATH": str(root / "containments.db"),
        }
        for patch in (
            mock.patch.dict("os.environ", environment),
            mock.patch.object(api, "docker_connector", lambda url: lambda: self.docker),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(api.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def order(self, **claims):
        return self.client.post("/orders", json={"order": sign(**claims)})

    def test_signed_orders_move_the_host(self):
        response = self.order()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["state"], "isolated")
        self.assertEqual(self.client.get(f"/containments/{ID}").json(), response.json())
        released = self.order(op="release", without=("ip", "ttl_min"))
        self.assertEqual(released.json()["state"], "released")

    def test_each_rejection_has_its_status(self):
        cases = (
            ("firma ajena", {"key": key_pair()[0]}, 403),
            ("equipo protegido", {"ip": "172.30.0.2"}, 409),
            ("contención desconocida", {"op": "release", "without": ("ip", "ttl_min")}, 404),
        )
        for name, claims, expected in cases:
            with self.subTest(name):
                self.assertEqual(self.order(**claims).status_code, expected)
        self.assertEqual(self.docker.calls, [])

    def test_failed_release_is_reported(self):
        self.order()
        self.docker.failing = {"connect vlan-corp"}
        response = self.order(op="release", without=("ip", "ttl_min"))
        self.assertEqual(response.status_code, 503)

    def test_status_reports_the_mode(self):
        self.assertEqual(self.client.get("/status").json(), {"simulated": False})


class ConfigurationTests(unittest.TestCase):
    def test_simulation_is_the_default_and_typos_prevent_startup(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertTrue(api.Settings().dry_run)
        for value in ("yes", "0", "no"):
            with (
                self.subTest(value),
                mock.patch.dict("os.environ", {"CONTAINMENT_DRY_RUN": value}),
                self.assertRaises(ValidationError),
            ):
                api.Settings()


if __name__ == "__main__":
    unittest.main()
