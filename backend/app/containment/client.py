"""Cliente del servicio de contención.

Distingue tres fallos porque exigen respuestas distintas: la orden no llegó, el servicio la
rechazó o no se sabe si la ejecutó.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Any, Literal

import httpx2
from pydantic import BaseModel, ConfigDict, ValidationError

from app.config import ContainmentSettings

from .orders import OrderSigner

# Supera lo que tarda el servicio en mover un contenedor y, si falla, restaurarlo.
TIMEOUT = httpx2.Timeout(30, connect=3)

State = Literal["applying", "isolated", "failed", "released", "expired", "lost"]


class ContainmentError(RuntimeError):
    """El servicio no ejecutó la operación."""


class ServiceUnavailable(ContainmentError):
    """No se pudo contactar con el servicio: la orden no llegó."""


class OrderRejected(ContainmentError):
    """El servicio recibió la orden y no la aceptó."""


class OperationFailed(ContainmentError):
    """El servicio aceptó la orden, pero no pudo modificar la red. Puede repetirse."""


class UnknownContainment(ContainmentError):
    """El servicio no tiene constancia de la contención."""


class OutcomeUnknown(ContainmentError):
    """La respuesta no llegó o no es válida: la orden pudo ejecutarse."""


class ContainmentStatus(BaseModel):
    """Estado de una contención según el servicio, que es quien actúa sobre la red."""

    model_config = ConfigDict(frozen=True)

    id: str
    ip: str
    ttl_min: int
    simulated: bool
    state: State
    kind: Literal["isolate", "block"] = "isolate"
    container_id: str | None = None
    isolated_at: datetime | None = None
    expires_at: datetime | None = None
    closed_at: datetime | None = None
    error: str | None = None


_ERRORS = {
    403: OrderRejected,
    404: UnknownContainment,
    409: OrderRejected,
    503: OperationFailed,
}


@dataclass(frozen=True)
class ContainmentClient:
    http: httpx2.Client

    @classmethod
    def from_env(cls) -> ContainmentClient:
        return cls(httpx2.Client(base_url=ContainmentSettings().url, timeout=TIMEOUT))

    def send(self, order: str) -> ContainmentStatus:
        return self._parse(self._request("POST", "/orders", json={"order": order}))

    def get(self, containment_id: str) -> ContainmentStatus:
        return self._parse(self._request("GET", f"/containments/{containment_id}"))

    def is_simulated(self) -> bool:
        simulated = self._request("GET", "/status").get("simulated")
        if not isinstance(simulated, bool):
            raise OutcomeUnknown("El servicio de contención no informó de su modo")
        return simulated

    def anchor(self, position: int, digest: str) -> None:
        """Entrega una huella de la auditoría; se rechaza si contradice las anteriores."""
        self._request("POST", "/audit/anchors", json={"position": position, "hash": digest})

    def anchors(self) -> dict[int, str]:
        try:
            return {
                int(item["position"]): str(item["hash"])
                for item in self._request("GET", "/audit/anchors")["anchors"]
            }
        except (KeyError, TypeError, ValueError) as error:
            raise OutcomeUnknown("Las huellas recibidas no son válidas") from error

    def _request(self, method: str, path: str, **options) -> dict[str, Any]:
        try:
            response = self.http.request(method, path, **options)
        except (httpx2.ConnectError, httpx2.ConnectTimeout) as error:
            raise ServiceUnavailable("El servicio de contención no está disponible") from error
        except httpx2.HTTPError as error:
            raise OutcomeUnknown("El servicio de contención no respondió") from error
        try:
            body = response.json()
        except ValueError as error:
            raise OutcomeUnknown("El servicio de contención no respondió con JSON") from error
        if response.status_code == 200 and isinstance(body, dict):
            return body
        detail = body.get("detail") if isinstance(body, dict) else None
        kind = _ERRORS.get(response.status_code, OutcomeUnknown)
        raise kind(str(detail or f"Respuesta inesperada ({response.status_code})"))

    @staticmethod
    def _parse(body: dict[str, Any]) -> ContainmentStatus:
        try:
            return ContainmentStatus.model_validate(body)
        except ValidationError as error:
            raise OutcomeUnknown("El estado recibido no es válido") from error


@dataclass(frozen=True)
class ContainmentGateway:
    """Lo necesario para contener: firmar una orden y entregarla."""

    signer: OrderSigner
    client: ContainmentClient


@lru_cache(maxsize=1)
def gateway_from_env() -> ContainmentGateway:
    """Se crea una sola vez para reutilizar las conexiones. Los errores no se guardan."""
    return ContainmentGateway(OrderSigner.from_env(), ContainmentClient.from_env())
