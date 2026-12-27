"""Sondas de estado del servicio."""

import logging

from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from app.db.database import get_engine

router = APIRouter()
log = logging.getLogger(__name__)


@router.get("/health")
def health():
    """Sonda de vida: el proceso HTTP atiende peticiones, sin evaluar dependencias."""
    return {"status": "ok"}


@router.get("/health/ready")
def readiness():
    """Sonda de disponibilidad: PostgreSQL acepta conexiones."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as error:
        log.exception("Falló la conexión a la base de datos")
        raise HTTPException(status_code=503, detail="Base de datos no disponible") from error
    return {"status": "ready"}
