"""Pruebas de autorización para los controles manuales de contención."""

import unittest
from uuid import uuid4

from app.auth.dependencies import AuthUser, require_admin_csrf, require_csrf
from fastapi import HTTPException
from starlette.requests import Request


def _auth_user(role: str) -> AuthUser:
    return AuthUser(
        user_id=1,
        email="operator@example.test",
        username="operator",
        role=role,
        session_id=uuid4(),
        csrf_token="expected-csrf-token",
        auth_method="password",
    )


class ManualActionAuthorizationTests(unittest.TestCase):
    @staticmethod
    def _request(csrf_token: str | None) -> Request:
        headers = []
        if csrf_token is not None:
            headers.append((b"x-csrf-token", csrf_token.encode()))
        return Request(
            {
                "type": "http",
                "http_version": "1.1",
                "method": "POST",
                "scheme": "http",
                "path": "/actions/1/release",
                "raw_path": b"/actions/1/release",
                "query_string": b"",
                "headers": headers,
                "server": ("testserver", 80),
                "client": ("testclient", 50000),
            }
        )

    def test_keep_and_release_require_a_valid_csrf_token(self):
        admin = _auth_user("admin")
        for token in (None, "wrong-token"):
            with self.subTest(token=token), self.assertRaises(HTTPException) as raised:
                require_csrf(self._request(token), admin)
            self.assertEqual(raised.exception.status_code, 403)

        self.assertIs(
            require_csrf(self._request(admin.csrf_token), admin),
            admin,
        )

    def test_analyst_cannot_keep_or_release_actions(self):
        analyst = _auth_user("analyst")
        with self.assertRaises(HTTPException) as raised:
            require_admin_csrf(analyst)
        self.assertEqual(raised.exception.status_code, 403)
        self.assertEqual(raised.exception.detail, "Permisos insuficientes")


if __name__ == "__main__":
    unittest.main()
