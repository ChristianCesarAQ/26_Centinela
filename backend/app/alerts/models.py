"""Contrato de entrada de las alertas del sensor.

La validación es estricta y ocurre en el límite del sistema: a partir de aquí, el
resto de los componentes puede asumir IP válidas, fechas con zona horaria y ventanas
coherentes.
"""

from __future__ import annotations

from datetime import datetime
from ipaddress import ip_address
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NonNegativeInt = Annotated[int, Field(ge=0)]
NonNegativeFloat = Annotated[float, Field(ge=0)]
Score = Annotated[float, Field(ge=0, le=1)]


class FlowFeatures(BaseModel):
    """Métricas de tráfico que el sensor calcula para una ventana de observación."""

    model_config = ConfigDict(extra="forbid", strict=True)

    dst_ports_distinct: NonNegativeInt
    dst_ips_distinct: NonNegativeInt
    # Opcional para admitir las alertas que un sensor anterior guardó sin entregar.
    failed_connections: NonNegativeInt | None = None
    syn_count: NonNegativeInt
    syn_ack_ratio: NonNegativeFloat
    pkt_count: NonNegativeInt
    mean_pkt_size: NonNegativeFloat


class UsualMax(BaseModel):
    """Máximos habituales de la línea base, que explican por qué se alertó."""

    model_config = ConfigDict(extra="forbid", strict=True)

    dst_ports_distinct: NonNegativeInt
    dst_ips_distinct: NonNegativeInt
    failed_connections: NonNegativeInt


class AnomalyAlert(BaseModel):
    """Actividad anómala iniciada por ``source_ip``.

    ``target_ip`` es su destino principal. Las métricas y el score describen toda la
    actividad del origen durante la ventana, aunque alcance a otros equipos.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    alert_id: UUID = Field(default_factory=uuid4)
    sensor_id: str = Field(min_length=1, max_length=64)
    source_ip: str = Field(min_length=1, max_length=255)
    target_ip: str = Field(min_length=1, max_length=255)
    observed_at: datetime
    window_start: datetime
    window_end: datetime
    features: FlowFeatures
    anomaly_score: Score
    usual_max: UsualMax | None = None  # ausente en las alertas de un sensor anterior

    @field_validator("sensor_id", "source_ip", "target_ip")
    @classmethod
    def identifiers_must_be_safe(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or any(ord(char) < 32 for char in normalized):
            raise ValueError("El identificador no puede estar vacío ni contener controles")
        return normalized

    @field_validator("observed_at", "window_start", "window_end")
    @classmethod
    def timestamps_must_have_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Las fechas deben incluir zona horaria")
        return value

    @field_validator("source_ip", "target_ip")
    @classmethod
    def endpoints_must_be_ips(cls, value: str) -> str:
        try:
            ip_address(value)
        except ValueError as error:
            raise ValueError("source_ip y target_ip deben ser direcciones IP válidas") from error
        return value

    @model_validator(mode="after")
    def validate_window(self) -> AnomalyAlert:
        if self.window_end <= self.window_start:
            raise ValueError("window_end debe ser posterior a window_start")
        if not self.window_start <= self.observed_at <= self.window_end:
            raise ValueError("observed_at debe estar dentro de la ventana de observación")
        return self
