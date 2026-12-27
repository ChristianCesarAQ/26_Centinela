"""Conexión a PostgreSQL configurada a través del entorno."""

import os
from functools import lru_cache
from urllib.parse import quote

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine


def database_url() -> str:
    """Obtiene la URL de conexión; ``DATABASE_URL`` prevalece sobre ``POSTGRES_*``.

    Usuario, contraseña y base de datos se codifican porque pueden contener caracteres
    reservados en una URL.
    """
    url = os.environ.get("DATABASE_URL")
    if url:
        return url

    user = os.environ.get("POSTGRES_USER")
    password = os.environ.get("POSTGRES_PASSWORD")
    database = os.environ.get("POSTGRES_DB")
    host = os.environ.get("POSTGRES_HOST", "localhost")
    port = os.environ.get("POSTGRES_PORT", "5432")
    if not all((user, password, database)):
        raise RuntimeError(
            "Define DATABASE_URL o POSTGRES_USER, POSTGRES_PASSWORD y POSTGRES_DB")
    return (
        f"postgresql+psycopg://{quote(user, safe='')}:{quote(password, safe='')}"
        f"@{host}:{port}/{quote(database, safe='')}"
    )


@lru_cache
def get_engine() -> Engine:
    """Motor único por proceso, para que todas las sesiones compartan las conexiones."""
    return create_engine(database_url(), pool_pre_ping=True)