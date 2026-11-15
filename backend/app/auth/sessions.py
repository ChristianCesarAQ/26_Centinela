"""Sesiones de servidor: el navegador solo guarda un token opaco."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuthSession, User


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(
    db: Session, user: User, method: str, ttl_hours: int
) -> tuple[str, AuthSession]:
    """Crea una sesión nueva (un token nuevo por cada login evita la fijación)."""
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    row = AuthSession(
        session_id=uuid4(),
        token_hash=hash_token(token),
        csrf_token=secrets.token_urlsafe(32),
        user_id=user.user_id,
        auth_method=method,
        expires_at=now + timedelta(hours=ttl_hours),
        last_seen_at=now,
    )
    db.add(row)
    db.flush()
    return token, row


def find_active_session(db: Session, token: str) -> AuthSession | None:
    return db.scalar(
        select(AuthSession).where(
            AuthSession.token_hash == hash_token(token),
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > datetime.now(timezone.utc),
        )
    )


def revoke_session(db: Session, row: AuthSession) -> None:
    row.revoked_at = datetime.now(timezone.utc)