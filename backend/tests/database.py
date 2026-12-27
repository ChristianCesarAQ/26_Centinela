"""Soporte de las pruebas que requieren PostgreSQL con las migraciones aplicadas."""

import os
import unittest
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.database import get_engine
from app.db.models import Alert, Host, Sensor
from tests.test_alerts import valid_alert

# Una fecha lejana excluye del límite horario las decisiones ya existentes.
FUTURE = datetime(2099, 1, 1, tzinfo=UTC)


@unittest.skipUnless(os.environ.get("POSTGRES_HOST"), "PostgreSQL no configurado")
class DatabaseTestCase(unittest.TestCase):
    """Cada prueba opera sobre una única conexión, que se revierte al terminar."""

    def setUp(self):
        self.connection = get_engine().connect()
        self.addCleanup(self.connection.close)
        outer = self.connection.begin()
        self.addCleanup(outer.rollback)
        self.session = self.new_session()
        self.addCleanup(self.session.close)
        sensor = Sensor(name="sensor-test")
        self.session.add(sensor)
        self.session.flush()
        self.sensor_pk = sensor.sensor_id

    def new_session(self, _bind=None):
        return Session(bind=self.connection, join_transaction_mode="create_savepoint")

    def _alert(self, **overrides):
        values = {
            "sensor_id": "sensor-test",
            "window_start": FUTURE - timedelta(seconds=10),
            "observed_at": FUTURE - timedelta(seconds=5),
            "window_end": FUTURE,
        }
        return valid_alert(**{**values, **overrides})

    def _alerts_of_test_sensor(self):
        return self.session.scalar(
            select(func.count()).select_from(Alert).where(Alert.sensor_id == self.sensor_pk)
        )

    def _register_host(self, ip, hostname, protected=False):
        now = datetime.now(UTC)
        self.session.add(
            Host(
                ip_address=ip,
                hostname=hostname,
                is_protected=protected,
                is_registered=True,
                first_seen=now,
                last_seen=now,
            )
        )
        self.session.flush()
