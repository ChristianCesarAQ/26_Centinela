"""Crea el primer administrador desde variables de entorno (idempotente).

entrypoint.sh lo ejecuta tras las migraciones. Si ya existe un admin no hace
nada. La contraseña nunca se imprime. Quita BOOTSTRAP_ADMIN_PASSWORD del .env
después del primer arranque.
"""

from __future__ import annotations

import os
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.database import get_engine
from app.db.models import AuditEvent, User

from .passwords import hash_password, validate_password_strength


def main() -> None:
    email = os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "").strip().casefold()
    password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    if not email or not password:
        print("Administrador inicial: no configurado (se omite)")
        return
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
                "Ya existe un usuario con BOOTSTRAP_ADMIN_EMAIL que no es admin; "
                "usa otro correo")
        username = re.sub(r"[^A-Za-z0-9._-]", "", email.split("@")[0])[:56] or "admin"
        if db.scalar(select(User.user_id).where(User.username == username)):
            username = f"{username}-admin"
        user = User(username=username, email=email,
                    password_hash=hash_password(password), role="admin")
        db.add(user)
        db.flush()
        db.add(AuditEvent(user_id=user.user_id, event_type="admin_bootstrapped",
                          entity_type="user", entity_id=str(user.user_id)))
    print(f"Administrador inicial creado: {email}")


if __name__ == "__main__":
    main()