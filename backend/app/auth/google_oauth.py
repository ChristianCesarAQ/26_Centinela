"""Cliente OpenID Connect de Google: código de autorización con PKCE.

Solo se acepta una identidad cuyo token esté firmado por Google, se haya emitido para
esta aplicación, corresponda al intento en curso y contenga un correo verificado.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from dataclasses import dataclass
from urllib.parse import urlencode

import requests
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token

from .config import AuthSettings

AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
SCOPES = "openid email profile"


class GoogleOAuthError(Exception):
    """Fallo identificado por un código propio, sin tokens ni secretos en el mensaje."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class GoogleIdentity:
    """Identidad verificada; ``subject`` es el identificador estable de la cuenta."""

    subject: str
    email: str


def build_authorization_url(
    settings: AuthSettings,
    state: str,
    nonce: str,
    code_verifier: str,
) -> str:
    client_id, _, redirect_uri = _google_credentials(settings)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    parameters = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPES,
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{AUTHORIZATION_ENDPOINT}?{parameters}"


def exchange_code_for_identity(
    settings: AuthSettings,
    code: str,
    code_verifier: str,
    expected_nonce: str,
) -> GoogleIdentity:
    """Canjea el código por un token de identidad y devuelve la identidad verificada.

    ``expected_nonce`` vincula el token con el intento de acceso y descarta tokens
    válidos obtenidos en otra sesión.
    """
    client_id, client_secret, redirect_uri = _google_credentials(settings)
    try:
        response = requests.post(
            TOKEN_ENDPOINT,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": code_verifier,
            },
            timeout=(3.05, 10),
            allow_redirects=False,
        )
        if response.is_redirect:
            raise GoogleOAuthError("unexpected_token_endpoint_redirect")
        response.raise_for_status()
        token_response = response.json()
    except GoogleOAuthError:
        raise
    except requests.RequestException as error:
        raise GoogleOAuthError("token_exchange_failed") from error
    except ValueError as error:
        raise GoogleOAuthError("invalid_token_response") from error

    if not isinstance(token_response, dict):
        raise GoogleOAuthError("invalid_token_response")
    encoded_id_token = token_response.get("id_token")
    if not isinstance(encoded_id_token, str) or not encoded_id_token:
        raise GoogleOAuthError("missing_id_token")

    try:
        claims = id_token.verify_oauth2_token(
            encoded_id_token,
            GoogleRequest(),
            audience=client_id,
        )
    except (GoogleAuthError, ValueError) as error:
        # La causa se deduce del mensaje y solo sirve para el diagnóstico: cualquiera
        # que sea, el acceso se deniega.
        message = str(error).casefold()
        if isinstance(error, TransportError) or "could not fetch certificates" in message:
            code = "google_signing_certificates_unavailable"
        elif "audience" in message:
            code = "invalid_id_token_audience"
        elif "expired" in message or "issued in the future" in message:
            code = "invalid_id_token_time"
        elif "issuer" in message:
            code = "invalid_id_token_issuer"
        elif "could not verify token signature" in message:
            code = "invalid_id_token_signature"
        elif "certificate for key id" in message:
            code = "google_signing_certificate_missing"
        elif "malformed" in message:
            code = "malformed_id_token"
        else:
            code = f"invalid_id_token_{type(error).__name__.casefold()}"
        raise GoogleOAuthError(code) from error

    token_nonce = claims.get("nonce")
    if not isinstance(token_nonce, str) or not hmac.compare_digest(
        token_nonce.encode("utf-8"), expected_nonce.encode("utf-8")
    ):
        raise GoogleOAuthError("nonce_mismatch")
    subject = claims.get("sub")
    email = claims.get("email")
    if (
        not isinstance(subject, str)
        or not subject
        or len(subject) > 255
        or not isinstance(email, str)
        or not email
        or len(email) > 255
        or claims.get("email_verified") is not True
    ):
        raise GoogleOAuthError("unverified_identity")
    return GoogleIdentity(subject=subject, email=email.strip().casefold())


def _google_credentials(settings: AuthSettings) -> tuple[str, str, str]:
    client_id = settings.google_client_id
    client_secret = settings.google_client_secret
    redirect_uri = settings.google_redirect_uri
    if not client_id or not client_secret or not redirect_uri:
        raise GoogleOAuthError("provider_not_configured")
    return client_id, client_secret, redirect_uri
