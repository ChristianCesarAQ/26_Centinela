"""Pruebas de la actividad de los hosts que registran las alertas."""

import unittest

from sqlalchemy import select

from app.db.models import Host
from app.db.repository import save_alert
from tests.database import DatabaseTestCase


class HostActivityTests(DatabaseTestCase):
    def test_alert_updates_the_activity_of_its_origin_and_target(self):
        self._register_host("172.31.0.66", "origen")
        alert = self._alert(source_ip="172.31.0.66")
        save_alert(self.session, alert)
        for ip in (alert.source_ip, alert.target_ip):
            seen = self.session.scalar(select(Host.last_seen).where(Host.ip_address == ip))
            self.assertEqual(seen, alert.observed_at)

    def test_unknown_origin_is_not_added_to_the_hosts(self):
        save_alert(self.session, self._alert(source_ip="203.0.113.25"))
        self.assertIsNone(
            self.session.scalar(select(Host).where(Host.ip_address == "203.0.113.25"))
        )


if __name__ == "__main__":
    unittest.main()
