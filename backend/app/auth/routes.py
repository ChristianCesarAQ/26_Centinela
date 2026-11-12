"""Autenticación de usuarios humanos con correo y contraseña."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import get_engine
from app.db.models import AuditEvent, AuthSession, User

from .config import COOKIE_NAME, LOCKOUT_MINUTES, MAX_FAILED_LOGINS, load_settings
from .dependencies import AuthUser, check_origin, require_csrf, require_user
from .passwords import (
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_password,
)
from .sessions import create_session, revoke_session

router = APIRouter(prefix="/auth", tags=["auth"])

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Mismo mensaje para correo inexistente, contraseña errónea, cuenta inactiva o
# bloqueada: así no se puede averiguar qué correos existen.
GENERIC_LOGIN_ERROR = "Credenciales inválidas o cuenta bloqueada temporalmente"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class RegisterRequest(BaseModel):
    # Sin campo "role": el registro público nunca puede elegir privilegios.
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
    return UserInfo(user_id=user.user_id, email=user.email,
                    username=user.username, role=user.role)


def _set_cookie(response: Response, token: str) -> None:
    settings = load_settings()
    # SameSite=Lax permite que la cookie viaje en la redirección de vuelta
    # desde Google (paso siguiente) sin exponerla a peticiones cruzadas.
    response.set_cookie(
        COOKIE_NAME, token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True, secure=settings.cookie_secure,
        samesite="lax", path="/",
    )


@router.get("/config", response_model=AuthConfig)
def auth_config():
    """Permite al frontend mostrar qué métodos de acceso están disponibles."""
    settings = load_settings()
    return AuthConfig(
        password_login=True,
        google_enabled=settings.google_configured,
        registration_enabled=settings.allow_registration,
    )


@router.post("/login", response_model=SessionInfo)
def login(body: LoginRequest, request: Request, response: Response):
    check_origin(request)
    settings = load_settings()
    email = body.email.strip().casefold()
    now = datetime.now(timezone.utc)
    failed = False
    with Session(get_engine()) as db:
        with db.begin():
            user = db.scalar(
                select(User).where(User.email == email).with_for_update())
            locked = bool(user and user.locked_until and user.locked_until > now)
            # Se verifica siempre (contra un hash ficticio si no hay usuario).
            password_ok = verify_password(
                user.password_hash if user else None, body.password)
            if user is None or locked or not user.is_active or not password_ok:
                failed = True
                if user is not None and not locked:
                    user.failed_login_count += 1
                    if user.failed_login_count >= MAX_FAILED_LOGINS:
                        user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
                        user.failed_login_count = 0
                db.add(AuditEvent(
                    user_id=user.user_id if user else None,
                    event_type="auth_login_failed",
                    entity_type="user",
                    entity_id=str(user.user_id) if user else "unknown",
                ))
            else:
                user.failed_login_count = 0
                user.locked_until = None
                user.last_login_at = now
                if needs_rehash(user.password_hash):
                    user.password_hash = hash_password(body.password)
                token, row = create_session(
                    db, user, "password", settings.session_ttl_hours)
                db.add(AuditEvent(
                    user_id=user.user_id, event_type="auth_login",
                    entity_type="user", entity_id=str(user.user_id)))
                info = SessionInfo(user=_user_info(user), csrf_token=row.csrf_token)
    # Se lanza fuera de la transacción para que el contador de fallos se confirme.
    if failed:
        raise HTTPException(status_code=401, detail=GENERIC_LOGIN_ERROR)
    _set_cookie(response, token)
    return info


@router.get("/me", response_model=SessionInfo)
def me(user: AuthUser = Depends(require_user)):
    """Recupera la sesión al recargar la página (incluye el token CSRF)."""
    return SessionInfo(
        user=UserInfo(user_id=user.user_id, email=user.email,
                      username=user.username, role=user.role),
        csrf_token=user.csrf_token,
    )


@router.post("/logout", status_code=204)
def logout(response: Response, user: AuthUser = Depends(require_csrf)):
    with Session(get_engine()) as db, db.begin():
        row = db.get(AuthSession, user.session_id)
        if row is not None:
            revoke_session(db, row)
        db.add(AuditEvent(
            user_id=user.user_id, event_type="auth_logout",
            entity_type="user", entity_id=str(user.user_id)))
    response.delete_cookie(
        COOKIE_NAME, path="/", httponly=True,
        secure=load_settings().cookie_secure, samesite="lax")


@router.post("/register", response_model=UserInfo, status_code=201)
def register(body: RegisterRequest, request: Request):
    """Desactivado por defecto. El rol siempre es 'analyst'.

    Un administrador se aprovisiona con app.auth.bootstrap (ver .env.example).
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
            user = User(username=body.username, email=email,
                        password_hash=hash_password(body.password), role="analyst")
            db.add(user)
            db.flush()
            db.add(AuditEvent(
                user_id=user.user_id, event_type="user_registered",
                entity_type="user", entity_id=str(user.user_id)))
            info = _user_info(user)
    except IntegrityError as error:
        raise HTTPException(
            status_code=409, detail="No se pudo crear la cuenta con esos datos") from error
    return info