"""Recepción de las alertas que envía el sensor."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.alerts import AnomalyAlert
from app.alerts.service import DuplicateAlertError, receive_alert
from app.auth.dependencies import require_sensor
from app.db.database import get_engine
from app.db.repository import UnknownSensorError

router = APIRouter()
log = logging.getLogger(__name__)


class AlertReceipt(BaseModel):
    alert_id: str
    alert_status: str


async def _alert_from_body(request: Request) -> AnomalyAlert:
    # AnomalyAlert usa el modo estricto de Pydantic, que solo admite fechas ISO 8601
    # y UUID en texto cuando valida JSON. FastAPI validaría el cuerpo ya convertido a
    # objetos de Python y rechazaría alertas correctas.
    try:
        return AnomalyAlert.model_validate_json(await request.body())
    except ValidationError as error:
        raise HTTPException(
            status_code=422,
            detail=error.errors(include_url=False, include_input=False, include_context=False),
        ) from error


@router.post(
    "/alerts",
    status_code=202,
    response_model=AlertReceipt,
    dependencies=[Depends(require_sensor)],
    responses={204: {"description": "Alerta descartada: afecta o procede de un host protegido."}},
)
def create_alert(alert: AnomalyAlert = Depends(_alert_from_body)):
    """Registra la alerta y responde sin esperar al análisis, que se realiza después.

    Una respuesta 202 garantiza que la alerta está guardada. Las que no alcanzan el umbral
    de análisis se registran directamente como ``logged``.
    """
    try:
        with Session(get_engine()) as session, session.begin():
            reception = receive_alert(session, alert)
    except UnknownSensorError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except DuplicateAlertError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except SQLAlchemyError as error:
        log.exception("No se pudo registrar la alerta")
        raise HTTPException(status_code=503, detail="Persistencia no disponible") from error
    if reception is None:
        return Response(status_code=204)
    return AlertReceipt(alert_id=str(reception.alert_id), alert_status=reception.status)
