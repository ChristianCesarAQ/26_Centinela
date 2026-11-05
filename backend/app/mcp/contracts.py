""" Contratos tipados para comandos autorizados de contención
    
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from ipaddress import ip_address
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ActionCommandType(StrEnum):
    QUARANTINE_HOST = "quarantine_host"


class ActionCommand(BaseModel):
    """Comando mínimo que MCP puede ejecutar después de una autorización"""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    action_type: ActionCommandType
    decision_id: int = Field(gt=0)
    alert_id: UUID
    target_host_id: int = Field(gt=0)
    target_ip: str
    ttl_min: int = Field(gt=0, le=30)
    nonce: str = Field(min_length=32, max_length=64)
    issued_at: datetime
    expires_at: datetime

    @field_validator("target_ip")
    @classmethod
    def target_ip_must_be_valid(cls, value: str) -> str:
        try:
            return str(ip_address(value))
        except ValueError as error:
            raise ValueError(
                "target_ip debe ser una dirección IP válida") from error

    @field_validator("nonce")
    @classmethod
    def nonce_must_be_ascii(cls, value: str) -> str:
        if not value.isascii():
            raise ValueError("nonce debe contener solo caracteres ASCII")
        return value

    @field_validator("expires_at")
    @classmethod
    def expiry_must_follow_issue(cls, value: datetime, info) -> datetime:
        issued_at = info.data.get("issued_at")
        if issued_at is not None and value <= issued_at:
            raise ValueError("expires_at debe ser posterior a issued_at")
        return value


class SignedActionCommand(BaseModel):
    """Comando serializado con la firma que MCP debe verificar"""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    command: ActionCommand
    signature: str = Field(min_length=80, max_length=128)
