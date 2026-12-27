"""Rutas de autenticación: acceso, sesión y registro."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import AuthSettings
from app.db.database import get_engine
from app.db.models import AuditEvent, AuthSession, User

from .dependencies import AuthUser, check_origin, require_csrf, require_user
from .passwords import (
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_password,
)
from .sessions import COOKIE_NAME, create_session, revoke_session

router = APIRouter(prefix="/auth", tags=["auth"])

MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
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
    registration_enabled: bool


def _user_info(user: User) -> UserInfo:
    return UserInfo(user_id=user.user_id, email=user.email, username=user.username, role=user.role)


def _set_cookie(response: Response, token: str) -> None:
    settings = AuthSettings()
    # La cookie solo la usan las peticiones del propio panel. Con SameSite=Strict, el
    # navegador no la envía en ninguna petición iniciada desde otro sitio.
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )


@router.get("/config", response_model=AuthConfig)
def auth_config():
    """Informa al panel, antes de iniciar sesión, de si admite nuevos registros."""
    return AuthConfig(registration_enabled=AuthSettings().allow_registration)


@router.post("/login", response_model=SessionInfo)
def login(body: LoginRequest, request: Request, response: Response):
    check_origin(request)
    settings = AuthSettings()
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
                token, row = create_session(db, user, settings.session_ttl_hours)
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
        COOKIE_NAME,
        path="/",
        httponly=True,
        secure=AuthSettings().cookie_secure,
        samesite="strict",
    )


@router.post("/register", response_model=UserInfo, status_code=201)
def register(body: RegisterRequest, request: Request):
    """Registra una cuenta con rol ``analyst``; está deshabilitado por defecto.

    El primer administrador se crea con ``app.auth.bootstrap``.
    """
    check_origin(request)
    if not AuthSettings().allow_registration:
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
