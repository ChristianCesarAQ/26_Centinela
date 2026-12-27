"""Rutas de autenticación: contraseña, Google, sesión y registro."""

from __future__ import annotations

import hmac
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from app.db.database import get_engine
from app.db.models import (
    AuditEvent,
    AuthSession,
    ExternalIdentity,
    OAuthLoginAttempt,
    User,
)
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import COOKIE_NAME, LOCKOUT_MINUTES, MAX_FAILED_LOGINS, load_settings
from .dependencies import AuthUser, check_origin, require_csrf, require_user
from .google_oauth import (
    GoogleIdentity,
    GoogleOAuthError,
    build_authorization_url,
    exchange_code_for_identity,
)
from .passwords import (
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_password,
)
from .sessions import create_session, hash_token, revoke_session

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
GOOGLE_STATE_COOKIE = "centinela_google_oauth_state"
GOOGLE_ATTEMPT_TTL_SECONDS = 600
# Respuesta única para correo inexistente, contraseña incorrecta y cuenta inactiva o
# bloqueada: distinguirlos permitiría enumerar las cuentas registradas.
GENERIC_LOGIN_ERROR = "Credenciales inválidas o cuenta bloqueada temporalmente"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class RegisterRequest(BaseModel):
    # No admite un rol: con extra="forbid", intentar asignarse privilegios es un error.
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=255)
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    password: str = Field(min_length=1, max_length=128)


class UserInfo(BaseModel):
    user_id: int
    email: str
    username: str
    role: str


class SessionInfo(BaseModel):
    user: UserInfo
    csrf_token: str


class AuthConfig(BaseModel):
    password_login: bool
    google_enabled: bool
    registration_enabled: bool


def _user_info(user: User) -> UserInfo:
    return UserInfo(user_id=user.user_id, email=user.email, username=user.username, role=user.role)


def _set_cookie(response: Response, token: str) -> None:
    settings = load_settings()
    # SameSite=Lax permite volver desde Google mediante navegación y, a la vez, impide
    # que otros sitios envíen la cookie en peticiones que modifican datos.
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


@router.get("/config", response_model=AuthConfig)
def auth_config():
    """Informa de los métodos de acceso habilitados en este despliegue."""
    settings = load_settings()
    return AuthConfig(
        password_login=True,
        google_enabled=settings.google_configured,
        registration_enabled=settings.allow_registration,
    )


def _google_redirect(
    settings,
    *,
    failed: bool,
    error_code: str = "google_failed",
) -> RedirectResponse:
    """Devuelve al panel cerrando el intento OAuth.

    Solo se transmiten códigos de error de una lista cerrada, para no exponer detalles
    internos en la URL.
    """
    destination = f"{settings.allowed_origins[0]}/panel"
    if failed:
        public_errors = {
            "google_failed",
            "google_account_unlinked",
            "google_registration_disabled",
            "google_inactive",
        }
        if error_code not in public_errors:
            error_code = "google_failed"
        destination = f"{settings.allowed_origins[0]}/login?{urlencode({'error': error_code})}"
    response = RedirectResponse(destination, status_code=303)
    response.delete_cookie(
        GOOGLE_STATE_COOKIE,
        path="/auth/google/callback",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def _consume_google_attempt(
    state: str | None,
    cookie_state: str | None,
) -> tuple[str, str] | None:
    """Valida e invalida el intento de acceso; devuelve su nonce y verificador PKCE.

    La cookie demuestra que el retorno llega al mismo navegador que inició el flujo. El
    intento se elimina al consultarlo, por lo que un enlace de retorno no es reutilizable.
    """
    if (
        not state
        or not cookie_state
        or not hmac.compare_digest(state.encode("utf-8"), cookie_state.encode("utf-8"))
    ):
        return None

    now = datetime.now(UTC)
    with Session(get_engine()) as db, db.begin():
        attempt = db.scalar(
            select(OAuthLoginAttempt)
            .where(OAuthLoginAttempt.state_hash == hash_token(state))
            .with_for_update()
        )
        if attempt is None:
            return None
        if attempt.expires_at <= now:
            db.delete(attempt)
            return None
        values = (attempt.nonce, attempt.code_verifier)
        db.delete(attempt)
    return values


def _google_user(
    db: Session,
    identity: GoogleIdentity,
    allow_registration: bool,
) -> User:
    """Obtiene o crea el usuario local que corresponde a una identidad de Google.

    Un correo ya registrado no se vincula automáticamente: hacerlo permitiría que quien
    controle esa dirección en Google tomara posesión de la cuenta local. Las cuentas
    nuevas reciben siempre el rol ``analyst``.
    """
    now = datetime.now(UTC)
    external = db.scalar(
        select(ExternalIdentity).where(
            ExternalIdentity.provider == "google",
            ExternalIdentity.subject == identity.subject,
        )
    )
    if external is not None:
        user = db.get(User, external.user_id)
        if user is None or not user.is_active:
            raise GoogleOAuthError("account_inactive")
        external.email = identity.email
        external.last_login_at = now
        user.last_login_at = now
        event_type = "auth_google_login"
    else:
        if db.scalar(select(User.user_id).where(User.email == identity.email)):
            raise GoogleOAuthError("identity_link_required")
        if not allow_registration:
            raise GoogleOAuthError("google_registration_disabled")
        local_part = identity.email.split("@", maxsplit=1)[0]
        username_prefix = re.sub(r"[^A-Za-z0-9._-]", "", local_part)[:48] or "google"
        username = f"{username_prefix}-{secrets.token_hex(6)}"
        user = User(
            username=username,
            email=identity.email,
            password_hash=None,
            role="analyst",
            last_login_at=now,
        )
        db.add(user)
        db.flush()
        db.add(
            ExternalIdentity(
                user_id=user.user_id,
                provider="google",
                subject=identity.subject,
                email=identity.email,
                last_login_at=now,
            )
        )
        event_type = "auth_google_registered"

    db.add(
        AuditEvent(
            user_id=user.user_id,
            event_type=event_type,
            entity_type="user",
            entity_id=str(user.user_id),
        )
    )
    return user


@router.get("/google")
def google_login():
    settings = load_settings()
    if not settings.google_configured:
        raise HTTPException(status_code=503, detail="El inicio con Google no está configurado")

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)
    now = datetime.now(UTC)
    with Session(get_engine()) as db, db.begin():
        db.execute(delete(OAuthLoginAttempt).where(OAuthLoginAttempt.expires_at <= now))
        db.add(
            OAuthLoginAttempt(
                state_hash=hash_token(state),
                nonce=nonce,
                code_verifier=code_verifier,
                expires_at=now + timedelta(seconds=GOOGLE_ATTEMPT_TTL_SECONDS),
            )
        )

    response = RedirectResponse(
        build_authorization_url(settings, state, nonce, code_verifier),
        status_code=302,
    )
    response.set_cookie(
        GOOGLE_STATE_COOKIE,
        state,
        max_age=GOOGLE_ATTEMPT_TTL_SECONDS,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/auth/google/callback",
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@router.get("/google/callback")
def google_callback(
    request: Request,
    code: str | None = Query(default=None, min_length=1, max_length=4096),
    state: str | None = Query(default=None, min_length=1, max_length=128),
    error: str | None = Query(default=None, max_length=128),
):
    settings = load_settings()
    attempt = _consume_google_attempt(
        state,
        request.cookies.get(GOOGLE_STATE_COOKIE),
    )
    if attempt is None:
        log.warning("Google OAuth callback rejected: invalid or expired state")
        return _google_redirect(settings, failed=True)
    if error is not None or code is None:
        return _google_redirect(settings, failed=True)

    nonce, code_verifier = attempt
    try:
        identity = exchange_code_for_identity(settings, code, code_verifier, nonce)
    except GoogleOAuthError as oauth_error:
        log.warning("Google OAuth callback failed: %s", oauth_error.code)
        return _google_redirect(settings, failed=True)

    try:
        with Session(get_engine()) as db, db.begin():
            user = _google_user(db, identity, settings.allow_google_registration)
            token, _ = create_session(db, user, "google", settings.session_ttl_hours)
    except GoogleOAuthError as oauth_error:
        log.warning("Google OAuth account rejected: %s", oauth_error.code)
        public_error = {
            "identity_link_required": "google_account_unlinked",
            "google_registration_disabled": "google_registration_disabled",
            "account_inactive": "google_inactive",
        }.get(oauth_error.code, "google_failed")
        return _google_redirect(settings, failed=True, error_code=public_error)
    except IntegrityError:
        log.warning("Google OAuth account creation conflicted with existing data")
        return _google_redirect(settings, failed=True)

    response = _google_redirect(settings, failed=False)
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return response


@router.post("/login", response_model=SessionInfo)
def login(body: LoginRequest, request: Request, response: Response):
    check_origin(request)
    settings = load_settings()
    email = body.email.strip().casefold()
    now = datetime.now(UTC)
    failed = False
    with Session(get_engine()) as db:
        with db.begin():
            user = db.scalar(select(User).where(User.email == email).with_for_update())
            locked = bool(user and user.locked_until and user.locked_until > now)
            # La verificación se realiza en todos los casos para que el tiempo de
            # respuesta no delate si la cuenta existe o está bloqueada.
            password_ok = verify_password(user.password_hash if user else None, body.password)
            if user is None or locked or not user.is_active or not password_ok:
                failed = True
                if user is not None and not locked:
                    user.failed_login_count += 1
                    if user.failed_login_count >= MAX_FAILED_LOGINS:
                        user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
                        user.failed_login_count = 0
                db.add(
                    AuditEvent(
                        user_id=user.user_id if user else None,
                        event_type="auth_login_failed",
                        entity_type="user",
                        entity_id=str(user.user_id) if user else "unknown",
                    )
                )
            else:
                user.failed_login_count = 0
                user.locked_until = None
                user.last_login_at = now
                if needs_rehash(user.password_hash):
                    user.password_hash = hash_password(body.password)
                token, row = create_session(db, user, "password", settings.session_ttl_hours)
                db.add(
                    AuditEvent(
                        user_id=user.user_id,
                        event_type="auth_login",
                        entity_type="user",
                        entity_id=str(user.user_id),
                    )
                )
                info = SessionInfo(user=_user_info(user), csrf_token=row.csrf_token)
    # El error se lanza una vez confirmada la transacción; dentro de ella se revertirían
    # el contador de intentos y el evento de auditoría.
    if failed:
        raise HTTPException(status_code=401, detail=GENERIC_LOGIN_ERROR)
    _set_cookie(response, token)
    return info


@router.get("/me", response_model=SessionInfo)
def me(user: AuthUser = Depends(require_user)):
    """Restablece la sesión tras recargar la página, incluido el token CSRF."""
    return SessionInfo(
        user=UserInfo(
            user_id=user.user_id, email=user.email, username=user.username, role=user.role
        ),
        csrf_token=user.csrf_token,
    )


@router.post("/logout", status_code=204)
def logout(response: Response, user: AuthUser = Depends(require_csrf)):
    with Session(get_engine()) as db, db.begin():
        row = db.get(AuthSession, user.session_id)
        if row is not None:
            revoke_session(db, row)
        db.add(
            AuditEvent(
                user_id=user.user_id,
                event_type="auth_logout",
                entity_type="user",
                entity_id=str(user.user_id),
            )
        )
    response.delete_cookie(
        COOKIE_NAME, path="/", httponly=True, secure=load_settings().cookie_secure, samesite="lax"
    )


@router.post("/register", response_model=UserInfo, status_code=201)
def register(body: RegisterRequest, request: Request):
    """Registra una cuenta con rol ``analyst``; está deshabilitado por defecto.

    El primer administrador se crea con ``app.auth.bootstrap``.
    """
    check_origin(request)
    if not load_settings().allow_registration:
        raise HTTPException(status_code=403, detail="El registro público está deshabilitado")
    email = body.email.strip().casefold()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=422, detail="Correo inválido")
    try:
        validate_password_strength(body.password)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    try:
        with Session(get_engine()) as db, db.begin():
            user = User(
                username=body.username,
                email=email,
                password_hash=hash_password(body.password),
                role="analyst",
            )
            db.add(user)
            db.flush()
            db.add(
                AuditEvent(
                    user_id=user.user_id,
                    event_type="user_registered",
                    entity_type="user",
                    entity_id=str(user.user_id),
                )
            )
            info = _user_info(user)
    except IntegrityError as error:
        raise HTTPException(
            status_code=409, detail="No se pudo crear la cuenta con esos datos"
        ) from error
    return info
