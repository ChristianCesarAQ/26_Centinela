import base64
import hashlib
import os
import unittest
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from unittest import mock
from urllib.parse import parse_qs, urlparse

from google.auth.exceptions import TransportError

from app.auth.config import load_settings
from app.auth.google_oauth import (
    GoogleIdentity,
    GoogleOAuthError,
    build_authorization_url,
    exchange_code_for_identity,
)
from app.auth.routes import (
    GOOGLE_STATE_COOKIE,
    _consume_google_attempt,
    _google_redirect,
    _google_user,
    google_login,
)
from app.auth.sessions import hash_token


def google_settings():
    env = {
        "GOOGLE_CLIENT_ID": "client-id",
        "GOOGLE_CLIENT_SECRET": "client-secret",
        "GOOGLE_REDIRECT_URI": "http://localhost:8000/auth/google/callback",
    }
    with mock.patch.dict(os.environ, env, clear=True):
        return load_settings()


class GoogleOAuthTests(unittest.TestCase):
    def test_google_success_redirects_to_panel(self):
        response = _google_redirect(google_settings(), failed=False)

        self.assertEqual(response.status_code, 303)
        self.assertEqual(
            response.headers["location"], "http://localhost:5173/panel")

    def test_google_failure_redirects_to_login_with_supported_error(self):
        response = _google_redirect(google_settings(), failed=True)

        self.assertEqual(response.status_code, 303)
        self.assertEqual(
            response.headers["location"],
            "http://localhost:5173/login?error=google_failed",
        )

    def test_google_account_conflict_redirects_with_safe_public_error(self):
        response = _google_redirect(
            google_settings(),
            failed=True,
            error_code="google_account_unlinked",
        )

        self.assertEqual(
            response.headers["location"],
            "http://localhost:5173/login?error=google_account_unlinked",
        )

    def test_google_redirect_does_not_expose_unknown_error_codes(self):
        response = _google_redirect(
            google_settings(),
            failed=True,
            error_code="internal-secret-detail",
        )

        self.assertIn("error=google_failed", response.headers["location"])

    def test_authorization_url_uses_state_nonce_and_pkce_s256(self):
        verifier = "a" * 64
        url = build_authorization_url(
            google_settings(), "state-value", "nonce-value", verifier)
        params = parse_qs(urlparse(url).query)
        expected_challenge = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode("ascii")).digest()
        ).rstrip(b"=").decode("ascii")

        self.assertEqual(params["state"], ["state-value"])
        self.assertEqual(params["nonce"], ["nonce-value"])
        self.assertEqual(params["code_challenge"], [expected_challenge])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertEqual(params["scope"], ["openid email profile"])
        self.assertNotIn(verifier, url)

    @mock.patch("app.auth.routes.get_engine")
    @mock.patch("app.auth.routes.Session")
    @mock.patch("app.auth.routes.load_settings")
    def test_login_route_sets_short_lived_http_only_state_cookie(
        self, load_settings_mock, session_type, _get_engine
    ):
        load_settings_mock.return_value = google_settings()
        session = session_type.return_value
        session.__enter__.return_value = session
        session.begin.return_value.__enter__.return_value = session

        response = google_login()

        params = parse_qs(urlparse(response.headers["location"]).query)
        cookies = SimpleCookie(response.headers["set-cookie"])
        state_cookie = cookies[GOOGLE_STATE_COOKIE]
        attempt = session.add.call_args.args[0]
        self.assertEqual(response.status_code, 302)
        self.assertEqual(params["state"], [state_cookie.value])
        self.assertEqual(attempt.state_hash, hash_token(state_cookie.value))
        self.assertTrue(state_cookie["httponly"])
        self.assertEqual(state_cookie["samesite"], "lax")
        self.assertEqual(state_cookie["path"], "/auth/google/callback")
        self.assertEqual(state_cookie["max-age"], "600")

    @mock.patch("app.auth.google_oauth.GoogleRequest")
    @mock.patch("app.auth.google_oauth.id_token.verify_oauth2_token")
    @mock.patch("app.auth.google_oauth.requests.post")
    def test_verifies_identity_token_and_nonce(self, post, verify, google_request):
        post.return_value.json.return_value = {"id_token": "signed-token"}
        post.return_value.is_redirect = False
        verify.return_value = {
            "sub": "google-subject",
            "email": "User@Example.com",
            "email_verified": True,
            "nonce": "expected-nonce",
        }

        identity = exchange_code_for_identity(
            google_settings(), "one-time-code", "verifier", "expected-nonce")

        self.assertEqual(identity.subject, "google-subject")
        self.assertEqual(identity.email, "user@example.com")
        post.assert_called_once()
        self.assertEqual(
            post.call_args.kwargs["data"]["code_verifier"], "verifier")
        verify.assert_called_once_with(
            "signed-token", google_request.return_value, audience="client-id")

    @mock.patch("app.auth.google_oauth.GoogleRequest")
    @mock.patch("app.auth.google_oauth.id_token.verify_oauth2_token")
    @mock.patch("app.auth.google_oauth.requests.post")
    def test_rejects_nonce_mismatch(self, post, verify, _google_request):
        post.return_value.json.return_value = {"id_token": "signed-token"}
        post.return_value.is_redirect = False
        verify.return_value = {
            "sub": "google-subject",
            "email": "user@example.com",
            "email_verified": True,
            "nonce": "different-nonce",
        }

        with self.assertRaisesRegex(GoogleOAuthError, "nonce_mismatch"):
            exchange_code_for_identity(
                google_settings(), "one-time-code", "verifier", "expected-nonce")

    @mock.patch("app.auth.google_oauth.GoogleRequest")
    @mock.patch("app.auth.google_oauth.id_token.verify_oauth2_token")
    @mock.patch("app.auth.google_oauth.requests.post")
    def test_rejects_unverified_email(self, post, verify, _google_request):
        post.return_value.json.return_value = {"id_token": "signed-token"}
        post.return_value.is_redirect = False
        verify.return_value = {
            "sub": "google-subject",
            "email": "user@example.com",
            "email_verified": False,
            "nonce": "expected-nonce",
        }

        with self.assertRaisesRegex(GoogleOAuthError, "unverified_identity"):
            exchange_code_for_identity(
                google_settings(), "one-time-code", "verifier", "expected-nonce")

    @mock.patch("app.auth.google_oauth.GoogleRequest")
    @mock.patch("app.auth.google_oauth.id_token.verify_oauth2_token")
    @mock.patch("app.auth.google_oauth.requests.post")
    def test_reports_id_token_audience_mismatch_without_token_details(
        self, post, verify, _google_request
    ):
        post.return_value.json.return_value = {"id_token": "signed-token"}
        post.return_value.is_redirect = False
        verify.side_effect = ValueError("Token audience does not match")

        with self.assertRaisesRegex(
            GoogleOAuthError, "invalid_id_token_audience"):
            exchange_code_for_identity(
                google_settings(), "one-time-code", "verifier", "expected-nonce")

    @mock.patch("app.auth.google_oauth.GoogleRequest")
    @mock.patch("app.auth.google_oauth.id_token.verify_oauth2_token")
    @mock.patch("app.auth.google_oauth.requests.post")
    def test_reports_google_certificate_fetch_failure_without_url_details(
        self, post, verify, _google_request
    ):
        post.return_value.json.return_value = {"id_token": "signed-token"}
        post.return_value.is_redirect = False
        verify.side_effect = TransportError("Could not fetch certificates at URL")

        with self.assertRaisesRegex(
            GoogleOAuthError, "google_signing_certificates_unavailable"):
            exchange_code_for_identity(
                google_settings(), "one-time-code", "verifier", "expected-nonce")

    @mock.patch("app.auth.google_oauth.GoogleRequest")
    @mock.patch("app.auth.google_oauth.id_token.verify_oauth2_token")
    @mock.patch("app.auth.google_oauth.requests.post")
    def test_reports_invalid_id_token_signature_without_token_details(
        self, post, verify, _google_request
    ):
        post.return_value.json.return_value = {"id_token": "signed-token"}
        post.return_value.is_redirect = False
        verify.side_effect = ValueError("Could not verify token signature.")

        with self.assertRaisesRegex(
            GoogleOAuthError, "invalid_id_token_signature"):
            exchange_code_for_identity(
                google_settings(), "one-time-code", "verifier", "expected-nonce")

    def test_google_registration_creates_only_an_analyst_identity(self):
        db = mock.Mock()
        db.scalar.side_effect = [None, None]
        db.flush.side_effect = lambda: setattr(db.add.call_args.args[0], "user_id", 17)

        user = _google_user(
            db, GoogleIdentity("google-subject", "user@example.com"), True)

        self.assertEqual(user.user_id, 17)
        self.assertEqual(user.role, "analyst")
        self.assertIsNone(user.password_hash)
        added = [call.args[0] for call in db.add.call_args_list]
        self.assertTrue(any(
            getattr(row, "provider", None) == "google"
            and row.subject == "google-subject"
            for row in added
        ))

    def test_google_registration_is_off_by_default(self):
        db = mock.Mock()
        db.scalar.side_effect = [None, None]

        with self.assertRaisesRegex(
            GoogleOAuthError, "google_registration_disabled"):
            _google_user(
                db, GoogleIdentity("google-subject", "user@example.com"), False)
        db.add.assert_not_called()

    def test_existing_email_is_not_silently_linked(self):
        db = mock.Mock()
        db.scalar.side_effect = [None, 42]

        with self.assertRaisesRegex(GoogleOAuthError, "identity_link_required"):
            _google_user(
                db, GoogleIdentity("google-subject", "user@example.com"), True)
        db.add.assert_not_called()

    @mock.patch("app.auth.routes.get_engine")
    @mock.patch("app.auth.routes.Session")
    def test_google_state_is_consumed_once(self, session_type, _get_engine):
        attempt = mock.Mock(
            nonce="nonce-value",
            code_verifier="verifier",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        )
        session = session_type.return_value
        session.__enter__.return_value = session
        session.begin.return_value.__enter__.return_value = session
        session.scalar.side_effect = [attempt, None]

        self.assertEqual(
            _consume_google_attempt("state-value", "state-value"),
            ("nonce-value", "verifier"),
        )
        self.assertIsNone(
            _consume_google_attempt("state-value", "state-value"))
        self.assertEqual(session.delete.call_count, 1)


if __name__ == "__main__":
    unittest.main()
