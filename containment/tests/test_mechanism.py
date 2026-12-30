"""Pruebas del traslado de contenedores entre redes, sin Docker."""

import unittest

from mechanism import DockerNetworks, MechanismError
from support import HOST, FakeDocker

CORPORATE = {"vlan-corp": HOST}
QUARANTINE = {"vlan-quarantine": "172.20.0.5"}


def networks(docker):
    return DockerNetworks(lambda: docker, "vlan-corp", "vlan-quarantine")


class LocateTests(unittest.TestCase):
    def test_finds_the_container_by_its_corporate_address(self):
        self.assertEqual(networks(FakeDocker(CORPORATE)).locate(HOST), "abc123")

    def test_missing_host_is_an_error(self):
        with self.assertRaises(MechanismError):
            networks(FakeDocker(CORPORATE)).locate("172.30.0.99")

    def test_host_with_other_networks_is_rejected_untouched(self):
        docker = FakeDocker(CORPORATE | {"vlan-mgmt": "172.21.0.4"})
        with self.assertRaisesRegex(MechanismError, "vlan-mgmt"):
            networks(docker).locate(HOST)
        self.assertEqual(docker.calls, [])


class IsolateTests(unittest.TestCase):
    def test_host_ends_only_in_quarantine(self):
        docker = FakeDocker(CORPORATE)
        networks(docker).isolate("abc123", HOST)
        self.assertEqual(set(docker.networks), {"vlan-quarantine"})

    def test_incomplete_isolation_restores_the_original_address(self):
        cases = (
            {"failing": ["connect vlan-quarantine"]},
            {"ignored": ["connect vlan-quarantine"]},
        )
        for case in cases:
            with self.subTest(case):
                docker = FakeDocker(CORPORATE, **case)
                with self.assertRaises(MechanismError):
                    networks(docker).isolate("abc123", HOST)
                self.assertEqual(docker.networks, {"vlan-corp": {"IPAddress": HOST}})


class ReleaseTests(unittest.TestCase):
    def test_host_recovers_its_address(self):
        for name, initial in (("en cuarentena", QUARANTINE), ("sin redes", {})):
            with self.subTest(name):
                docker = FakeDocker(initial)
                networks(docker).release("abc123", HOST)
                self.assertEqual(docker.networks, {"vlan-corp": {"IPAddress": HOST}})

    def test_repeating_it_changes_nothing(self):
        docker = FakeDocker(CORPORATE)
        networks(docker).release("abc123", HOST)
        self.assertEqual(docker.calls, [])

    def test_leaves_quarantine_if_both_networks_are_attached(self):
        docker = FakeDocker(CORPORATE | QUARANTINE)
        networks(docker).release("abc123", HOST)
        self.assertEqual(docker.calls, ["disconnect vlan-quarantine"])

    def test_failure_keeps_the_host_in_quarantine(self):
        docker = FakeDocker(QUARANTINE, failing=["connect vlan-corp"])
        with self.assertRaises(MechanismError):
            networks(docker).release("abc123", HOST)
        self.assertEqual(set(docker.networks), {"vlan-quarantine"})

    def test_unrelated_state_is_not_modified(self):
        docker = FakeDocker({"otra-red": "10.0.0.5"})
        with self.assertRaises(MechanismError):
            networks(docker).release("abc123", HOST)
        self.assertEqual(docker.calls, [])


class InspectionTests(unittest.TestCase):
    def test_isolation_reflects_the_real_network(self):
        cases = (
            ("en cuarentena", QUARANTINE, "abc123", True),
            ("sin redes", {}, "abc123", True),
            ("devuelto a mano", CORPORATE, "abc123", False),
            ("en ambas redes", CORPORATE | QUARANTINE, "abc123", False),
            ("contenedor recreado", CORPORATE, "anterior", False),
        )
        for name, initial, target, expected in cases:
            with self.subTest(name):
                self.assertIs(networks(FakeDocker(initial)).is_isolated(target), expected)

    def test_unreachable_docker_does_not_mean_the_host_is_free(self):
        with self.assertRaises(MechanismError):
            networks(FakeDocker({}, failing=["list"])).is_isolated("abc123")


if __name__ == "__main__":
    unittest.main()
