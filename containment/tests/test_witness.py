"""Pruebas del testigo de la auditoría."""

import unittest
from unittest import mock

from fastapi.testclient import TestClient

import api
from witness import Anchor, AnchorConflict, Witness

FIRST = Anchor(position=3, hash="a" * 64)
SECOND = Anchor(position=5, hash="b" * 64)


class WitnessTests(unittest.TestCase):
    def setUp(self):
        self.witness = Witness(":memory:")
        self.addCleanup(self.witness.close)

    def test_anchors_only_move_forward(self):
        for anchor in (FIRST, SECOND, SECOND):
            self.witness.record(anchor)
        for conflicting in (
            FIRST,
            Anchor(position=4, hash="c" * 64),
            Anchor(position=5, hash="c" * 64),
        ):
            with self.subTest(conflicting), self.assertRaises(AnchorConflict):
                self.witness.record(conflicting)
        self.assertEqual(self.witness.anchors(), [FIRST, SECOND])

    def test_api_offers_no_way_to_change_an_anchor(self):
        with mock.patch.object(api.app.state, "witness", self.witness, create=True):
            client = TestClient(api.app)
            self.assertEqual(
                client.post("/audit/anchors", json=FIRST.model_dump()).status_code, 200
            )
            altered = {"position": 3, "hash": "c" * 64}
            self.assertEqual(client.post("/audit/anchors", json=altered).status_code, 409)
            for method in ("PUT", "PATCH", "DELETE"):
                self.assertEqual(client.request(method, "/audit/anchors").status_code, 405)
            self.assertEqual(client.get("/audit/anchors").json(), {"anchors": [FIRST.model_dump()]})


if __name__ == "__main__":
    unittest.main()
