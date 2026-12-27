"""Pruebas de validación del inventario, sin base de datos."""

import json
import unittest

from app.db.seed import DEFAULT_INVENTORY_FILE, Inventory, load_inventory


def parse_inventory(data):
    return Inventory.model_validate_json(json.dumps(data))


def host(**overrides):
    return {"ip": "172.30.0.11", "hostname": "client-a", **overrides}


class InventoryFileTests(unittest.TestCase):
    def test_shipped_inventory_protects_infrastructure(self):
        inventory = load_inventory(DEFAULT_INVENTORY_FILE)
        protected = {entry.hostname for entry in inventory.hosts if entry.protected}
        self.assertEqual(protected, {"gateway", "backend", "mcp-worker"})
        self.assertIn("sensor-lab", {entry.name for entry in inventory.sensors})

    def test_normalizes_ip(self):
        inventory = parse_inventory({"hosts": [host(ip="::0001")], "sensors": []})
        self.assertEqual(inventory.hosts[0].ip, "::1")

    def test_rejects_invalid_inventories(self):
        other = host(ip="172.30.0.12", hostname="client-b")
        cases = {
            "IP inválida": [host(ip="client-a")],
            "campo desconocido": [host(role="admin")],
            "protected como texto": [host(protected="true")],
            "hostname vacío": [host(hostname="")],
            "IP repetida": [host(), {**other, "ip": "172.30.0.11"}],
            "hostname repetido": [host(), {**other, "hostname": "client-a"}],
        }
        for name, hosts in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(ValueError):
                    parse_inventory({"hosts": hosts, "sensors": []})

    def test_rejects_repeated_sensor(self):
        sensors = [{"name": "sensor-lab"}, {"name": "sensor-lab"}]
        with self.assertRaises(ValueError):
            parse_inventory({"hosts": [], "sensors": sensors})


if __name__ == "__main__":
    unittest.main()
