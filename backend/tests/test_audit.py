"""Pruebas de la cadena de auditoría y de su testigo."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from app.audit import GENESIS, AuditTampered, AuditWitness, Link, verify, verify_database
from app.containment.client import OrderRejected
from app.db.database import get_engine
from app.db.models import AuditEvent
from tests.containment_lab import ContainmentLab
from tests.database import DatabaseTestCase


def event(entity_id="1", event_type="prueba"):
    return AuditEvent(event_type=event_type, entity_type="prueba", entity_id=entity_id)


class AuditTestCase(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        # Otras pruebas confirman y eliminan registros: se parte de una auditoría vacía, que
        # la transacción de la prueba restaura al terminar.
        self.session.execute(delete(AuditEvent))
        self.lab = ContainmentLab()
        self.client = self.lab.gateway.client
        self._add("1", "dos «ñ»", 'tres "comillas" \\ \n')

    def _add(self, *entity_ids):
        for entity_id in entity_ids:
            self.session.add(event(entity_id))
        self.session.flush()
        self._seal()

    def _seal(self):
        # La transacción de la prueba no se confirma: se adelanta lo que ocurriría entonces.
        self.session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        self.session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        self.session.commit()

    def _anchor(self):
        AuditWitness(self.new_session, lambda: self.client).run_once()

    def _verify(self):
        self.session.expire_all()
        return verify_database(self.session, self.client.anchors())

    def _assert_tampered(self, reason):
        with self.assertRaisesRegex(AuditTampered, reason):
            self._verify()

    def _at(self, position):
        return AuditEvent.chain_position == position


class ChainTests(AuditTestCase):
    def test_untouched_audit_is_valid(self):
        self.assertEqual(self._verify().position, 3)

    def test_any_change_is_detected(self):
        changes = {
            "event_type": "otro",
            "entity_id": "9",
            "occurred_at": func.now() + text("interval '1 microsecond'"),
        }
        for column, value in changes.items():
            with self.subTest(column), self.session.begin_nested() as savepoint:
                self.session.execute(update(AuditEvent).where(self._at(2)).values({column: value}))
                self._assert_tampered("modificado")
                savepoint.rollback()

    def test_removed_record_is_detected(self):
        self.session.execute(delete(AuditEvent).where(self._at(2)))
        self._assert_tampered("falta alguno")

    def test_record_outside_the_chain_is_detected(self):
        self.session.execute(text("ALTER TABLE audit_events DISABLE TRIGGER audit_events_seal"))
        self.session.add(event())
        self.session.flush()
        self._assert_tampered("no pertenecen")


@unittest.skipUnless(os.environ.get("POSTGRES_HOST"), "PostgreSQL no configurado")
class ConcurrentChainTests(unittest.TestCase):
    """Los bloqueos solo se observan entre conexiones, por lo que confirma sus datos."""

    def _events(self, session):
        return session.scalars(select(AuditEvent).order_by(AuditEvent.chain_position)).all()

    def _insert(self, number):
        with Session(get_engine()) as session, session.begin():
            session.execute(text("SET LOCAL lock_timeout = '10s'"))
            session.add_all([event(f"{number}-{item}", "concurrente") for item in range(3)])

    def _delete(self):
        with Session(get_engine()) as session, session.begin():
            session.execute(delete(AuditEvent).where(AuditEvent.event_type == "concurrente"))

    def test_simultaneous_transactions_form_a_single_chain(self):
        with Session(get_engine()) as session:
            before = self._events(session)
        last = Link(before[-1].chain_position, before[-1].chain_hash) if before else GENESIS
        self.addCleanup(self._delete)
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(self._insert, range(24)))
        with Session(get_engine()) as session:
            new = [item for item in self._events(session) if item.chain_position > last.position]
        self.assertEqual(verify(new, {}, last).position, last.position + 72)


class WitnessTests(AuditTestCase):
    def test_rebuilt_chain_is_detected(self):
        self._anchor()
        self.session.execute(update(AuditEvent).where(self._at(2)).values(entity_id="9"))
        self.session.execute(update(AuditEvent).values(chain_position=None, chain_hash=None))
        for audit_id in self.session.scalars(select(AuditEvent.audit_id).order_by("audit_id")):
            self.session.execute(text("SELECT seal_audit_event(:id)"), {"id": audit_id})
        verify_database(self.session, {})  # por sí sola, la cadena rehecha parece correcta
        self._assert_tampered("se rehízo")

    def test_removed_final_records_are_detected(self):
        self._anchor()
        self.session.execute(delete(AuditEvent).where(self._at(3)))
        verify_database(self.session, {})
        self._assert_tampered("Faltan registros")

    def test_witness_rejects_a_chain_that_goes_back(self):
        self._anchor()
        self.session.execute(delete(AuditEvent).where(self._at(3)))
        self.session.commit()
        with self.assertRaises(OrderRejected):
            self._anchor()

    def test_unchanged_head_is_delivered_once(self):
        witness = AuditWitness(self.new_session, lambda: self.client)
        witness.run_once()
        witness.run_once()
        self.assertEqual(self.lab.orders, 1)
        self._add("4")
        witness.run_once()
        self.assertEqual(set(self.client.anchors()), {3, 4})


if __name__ == "__main__":
    unittest.main()
