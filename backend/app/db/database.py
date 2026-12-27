"""Conexión a PostgreSQL."""

from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from app.config import DatabaseSettings


@lru_cache
def get_engine() -> Engine:
    """Motor único por proceso, para que todas las sesiones compartan las conexiones."""
    return create_engine(DatabaseSettings().url, pool_pre_ping=True)
