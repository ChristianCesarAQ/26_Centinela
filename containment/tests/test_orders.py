"""Pruebas de autenticidad, vigencia y contenido de las órdenes."""

import unittest
from datetime import UTC, datetime, timedelta

from orders import InvalidOrder, IsolateOrder, KeepOrder, OrderVerifier, ReleaseOrder
from support import HOST, ID, PUBLIC_KEY, key_pair, sign


class OrderVerifierTests(unittest.TestCase):
    def setUp(self):
        self.verifier = OrderVerifier(PUBLIC_KEY)

    def assert_rejected(self, token):
        with self.assertRaises(InvalidOrder):
            self.verifier.verify(token)

    def test_authentic_orders_are_accepted(self):
        self.assertEqual(
            self.verifier.verify(sign()),
            IsolateOrder(op="isolate", containment=ID, ip=HOST, ttl_min=30),
        )
        for op, kind in (("keep", KeepOrder), ("release", ReleaseOrder)):
            order = self.verifier.verify(sign(op=op, without=("ip", "ttl_min")))
            self.assertIsInstance(order, kind)

    def test_altered_order_is_rejected(self):
        header, _, signature = sign().split(".")
        _, other_payload, _ = sign(ip="172.30.0.13").split(".")
        self.assert_rejected(f"{header}.{other_payload}.{signature}")

    def test_order_from_another_issuer_is_rejected(self):
        self.assert_rejected(sign(key=key_pair()[0]))

    def test_unsigned_order_is_rejected(self):
        self.assert_rejected(sign(key=None, algorithm="none"))

    def test_order_outside_its_validity_is_rejected(self):
        now = datetime.now(UTC)
        self.assert_rejected(sign(exp=now - timedelta(seconds=1)))
        self.assert_rejected(sign(iat=now + timedelta(seconds=30)))

    def test_order_for_another_service_is_rejected(self):
        self.assert_rejected(sign(aud="otro-servicio"))

    def test_validity_and_audience_are_mandatory(self):
        for claim in ("aud", "iat", "exp"):
            with self.subTest(claim):
                self.assert_rejected(sign(without=(claim,)))

    def test_content_is_validated_even_if_the_signature_is_authentic(self):
        cases = (
            {"op": "delete"},
            {"ip": "backend"},
            {"ip": "172.30.0.12; rm"},
            {"ttl_min": 31},
            {"ttl_min": 0},
            {"ttl_min": "30"},
            {"containment": "corto"},
            {"command": "sh"},
            {"op": "release"},  # con dirección y plazo, que no le corresponden
        )
        for claims in cases:
            with self.subTest(claims):
                self.assert_rejected(sign(**claims))


if __name__ == "__main__":
    unittest.main()
