"""Pruebas de acceso y sesión; requieren PostgreSQL con las migraciones aplicadas."""

import os
import unittest
from datetime import UTC, datetime, timedelta
from unittest import mock

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import main
from app.auth import dependencies, routes
from app.auth.config import COOKIE_NAME, MAX_FAILED_LOGINS
from app.auth.passwords import hash_password
from app.db.database import get_engine
from app.db.models import AuditEvent, User

EMAIL = "acceso@example.test"
PASSWORD = "una-clave-larga-123"


@unittest.skipUnless(
    os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_HOST"),
    "PostgreSQL no configurado",
)
class LoginTests(unittest.TestCase):
    def setUp(self):
        self.connection = get_engine().connect()
        self.addCleanup(self.connection.close)
        outer = self.connection.begin()
        self.addCleanup(outer.rollback)

        # Las rutas operan sobre la conexión de la prueba, que se revierte al terminar.
        def session(_bind=None):
            return Session(bind=self.connection, join_transaction_mode="create_savepoint")

        for module in (routes, dependencies):
            patcher = mock.patch.object(module, "Session", session)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.db = session()
        self.addCleanup(self.db.close)
        self.user = User(
            username="acceso", email=EMAIL, password_hash=hash_password(PASSWORD), role="analyst"
        )
        self.db.add(self.user)
        self.db.commit()
        self.client = TestClient(main.app)

    def _login(self, password=PASSWORD, email=EMAIL, **kwargs):
        return self.client.post(
            "/auth/login", json={"email": email, "password": password}, **kwargs
        )

    def _events(self):
        return self.db.scalars(
            select(AuditEvent.event_type)
            .where(AuditEvent.user_id == self.user.user_id)
            .order_by(AuditEvent.audit_id)
        ).all()

    def test_login_opens_a_session_with_a_protected_cookie(self):
        response = self._login(email=EMAIL.upper())
        self.assertEqual(response.status_code, 200)
        cookie = response.headers["set-cookie"].casefold()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)
        me = self.client.get("/auth/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json(), response.json())
        self.assertEqual(self._events(), ["auth_login"])

    def test_failures_do_not_reveal_whether_the_account_exists(self):
        wrong = self._login(password="otra-clave-larga-1")
        unknown = self._login(email="nadie@example.test")
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual((unknown.status_code, unknown.json()), (401, wrong.json()))
        self.assertNotIn(COOKIE_NAME, self.client.cookies)

    def test_account_is_locked_after_repeated_failures_until_it_expires(self):
        for _ in range(MAX_FAILED_LOGINS):
            self.assertEqual(self._login(password="otra-clave-larga-1").status_code, 401)
        self.assertEqual(self._login().status_code, 401)

        self.db.refresh(self.user)
        self.assertGreater(self.user.locked_until, datetime.now(UTC))
        self.user.locked_until = datetime.now(UTC) - timedelta(seconds=1)
        self.db.commit()
        self.assertEqual(self._login().status_code, 200)

    def test_inactive_account_cannot_log_in_and_loses_its_session(self):
        self.assertEqual(self._login().status_code, 200)
        self.user.is_active = False
        self.db.commit()
        self.assertEqual(self.client.get("/auth/me").status_code, 401)
        self.assertEqual(self._login().status_code, 401)

    def test_login_from_another_origin_is_rejected(self):
        response = self._login(headers={"Origin": "https://otro.example"})
        self.assertEqual(response.status_code, 403)

    def test_logout_requires_csrf_and_revokes_the_session(self):
        csrf = self._login().json()["csrf_token"]
        token = self.client.cookies[COOKIE_NAME]
        self.assertEqual(self.client.post("/auth/logout").status_code, 403)
        response = self.client.post("/auth/logout", headers={"X-CSRF-Token": csrf})
        self.assertEqual(response.status_code, 204)

        # Un token copiado antes de salir tampoco debe servir.
        self.client.cookies.set(COOKIE_NAME, token)
        self.assertEqual(self.client.get("/auth/me").status_code, 401)

    def test_registration_is_closed_by_default(self):
        self.assertEqual(self.client.get("/auth/config").json(), {"registration_enabled": False})
        response = self.client.post(
            "/auth/register",
            json={"email": "nuevo@example.test", "username": "nuevo", "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
