"""Controles de acceso de la API: sesión, rol, CSRF y credencial del sensor."""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.db.database import get_engine
from app.db.models import User

from .config import COOKIE_NAME, load_settings
from .sessions import find_active_session


@dataclass(frozen=True)
class AuthUser:
    user_id: int
    email: str
    username: str
    role: str
    session_id: UUID
    csrf_token: str
    auth_method: str


def _unauthorized() -> HTTPException:
    return HTTPException(status_code=401, detail="No autenticado")


def check_origin(request: Request) -> None:
    """Rechaza peticiones emitidas por un sitio no autorizado.

    Los navegadores incluyen ``Origin`` en las peticiones que modifican datos. Su
    ausencia indica un cliente de otro tipo, ajeno a los ataques CSRF.
    """
    origin = request.headers.get("origin")
    if origin is None:
        return
    if origin.rstrip("/") not in load_settings().allowed_origins:
        raise HTTPException(status_code=403, detail="Origen no permitido")


def require_user(request: Request) -> AuthUser:
    """Exige una sesión vigente de un usuario activo."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise _unauthorized()
    # Usa una sesión de base de datos propia: las rutas abren la suya con
    # session.begin(), que falla si ya existe una transacción iniciada.
    with Session(get_engine()) as db, db.begin():
        row = find_active_session(db, token)
        if row is None:
            raise _unauthorized()
        user = db.get(User, row.user_id)
        # El rol y el estado se consultan en cada petición para que revocar un permiso
        # o desactivar una cuenta tenga efecto inmediato.
        if user is None or not user.is_active:
            raise _unauthorized()
        now = datetime.now(timezone.utc)
        # Se actualiza como máximo cada cinco minutos: el panel consulta la API de forma
        # periódica y una escritura por petición no aportaría información útil.
        if now - row.last_seen_at > timedelta(minutes=5):
            row.last_seen_at = now
        return AuthUser(
            user_id=user.user_id,
            email=user.email,
            username=user.username,
            role=user.role,
            session_id=row.session_id,
            csrf_token=row.csrf_token,
            auth_method=row.auth_method,
        )


def require_admin(user: AuthUser = Depends(require_user)) -> AuthUser:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Permisos insuficientes")
    return user


def require_csrf(request: Request, user: AuthUser = Depends(require_user)) -> AuthUser:
    """Exige, además de la sesión, un origen autorizado y el token CSRF asociado."""
    check_origin(request)
    sent = request.headers.get("x-csrf-token", "")
    if not hmac.compare_digest(sent.encode(), user.csrf_token.encode()):
        raise HTTPException(status_code=403, detail="Token CSRF inválido")
    return user


def require_admin_csrf(user: AuthUser = Depends(require_csrf)) -> AuthUser:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Permisos insuficientes")
    return user


def require_sensor(x_sensor_key: str | None = Header(default=None)) -> None:
    """Autentica al sensor mediante un secreto compartido.

    Sin una clave válida configurada se rechazan todas las peticiones: la falta de
    configuración nunca equivale a acceso libre.
    """
    try:
        expected = load_settings().sensor_api_key
    except ValueError:
        expected = None
    if not expected:
        raise HTTPException(
            status_code=503, detail="Autenticación de servicio no configurada")
    if x_sensor_key is None or not hmac.compare_digest(
        x_sensor_key.encode(), expected.encode()
    ):
        raise HTTPException(status_code=401, detail="Credencial de servicio inválida")