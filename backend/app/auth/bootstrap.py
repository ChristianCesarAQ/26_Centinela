"""Crea el primer administrador a partir de variables de entorno.

Resuelve el acceso inicial sin credenciales por defecto. entrypoint.sh lo ejecuta en
cada arranque y no tiene efecto si ya existe un administrador. Una vez creado, conviene
retirar BOOTSTRAP_ADMIN_PASSWORD del entorno.
"""

from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import BootstrapSettings
from app.db.database import get_engine
from app.db.models import AuditEvent, User

from .passwords import hash_password, validate_password_strength


def main() -> None:
    settings = BootstrapSettings()
    if settings.email is None or settings.password is None:
        print("Administrador inicial: no configurado (se omite)")
        return
    email = settings.email.casefold()
    password = settings.password.get_secret_value()
    try:
        validate_password_strength(password)
    except ValueError as error:
        raise SystemExit(f"BOOTSTRAP_ADMIN_PASSWORD inválida: {error}") from error

    with Session(get_engine()) as db, db.begin():
        if db.scalar(select(func.count()).select_from(User).where(User.role == "admin")):
            print("Administrador inicial: ya existe un administrador (no se crea otro)")
            return
        if db.scalar(select(User.user_id).where(User.email == email)):
            raise SystemExit(
                "Ya existe un usuario con BOOTSTRAP_ADMIN_EMAIL que no es admin; usa otro correo"
            )
        username = re.sub(r"[^A-Za-z0-9._-]", "", email.split("@")[0])[:56] or "admin"
        if db.scalar(select(User.user_id).where(User.username == username)):
            username = f"{username}-admin"
        user = User(
            username=username, email=email, password_hash=hash_password(password), role="admin"
        )
        db.add(user)
        db.flush()
        db.add(
            AuditEvent(
                user_id=user.user_id,
                event_type="admin_bootstrapped",
                entity_type="user",
                entity_id=str(user.user_id),
            )
        )
    print(f"Administrador inicial creado: {email}")


if __name__ == "__main__":
    main()
