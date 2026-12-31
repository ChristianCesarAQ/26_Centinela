"""Entrada de alertas para los sensores, separada de la API del panel.

Escucha en su propio puerto, solo admite TLS 1.3 y no ofrece ninguna otra ruta. Así puede
exponerse a la red en la que están los sensores sin publicar el panel.
"""

from __future__ import annotations

import logging
import ssl
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
from cryptography import x509
from fastapi import FastAPI

from app.tls import RENEWAL_MARGIN

from .ingest import router as ingest_router

log = logging.getLogger("app.api.sensor_server")

PORT = 8443
START_TIMEOUT_S = 10

sensor_app = FastAPI(
    title="Centinela-IA: sensores", docs_url=None, redoc_url=None, openapi_url=None
)
sensor_app.include_router(ingest_router)


class SensorServer:
    """Ejecuta la entrada de los sensores en un hilo del backend."""

    def __init__(
        self, certificate: Path, private_key: Path, *, host: str = "0.0.0.0", port: int = PORT
    ) -> None:
        self._certificate = certificate
        self._server = uvicorn.Server(
            uvicorn.Config(
                sensor_app,
                host=host,
                port=port,
                ssl_certfile=certificate,
                ssl_keyfile=private_key,
                ssl_context_factory=_tls_1_3,
                log_config=None,
                server_header=False,
            )
        )
        self._thread = threading.Thread(target=self._server.run, name="sensores", daemon=True)

    @property
    def port(self) -> int:
        return self._server.servers[0].sockets[0].getsockname()[1]

    def start(self) -> None:
        """Vuelve cuando ya admite conexiones; si no puede, impide el arranque.

        Un backend en marcha que no recibe alertas parecería una red sin incidentes.
        """
        self._warn_before_expiry()
        self._thread.start()
        deadline = time.monotonic() + START_TIMEOUT_S
        while time.monotonic() < deadline:
            if self._server.started:
                return
            if not self._thread.is_alive():
                break
            time.sleep(0.05)
        raise RuntimeError("No se pudo iniciar la entrada de alertas de los sensores")

    def stop(self, timeout: float = 5) -> None:
        self._server.should_exit = True
        self._thread.join(timeout)

    def _warn_before_expiry(self) -> None:
        expiry = x509.load_pem_x509_certificate(self._certificate.read_bytes()).not_valid_after_utc
        if datetime.now(UTC) >= expiry - RENEWAL_MARGIN:
            log.warning(
                "El certificado de la API vence el %s; renuévalo con 'docker compose run --rm "
                "keygen' y reinicia el backend",
                expiry.date(),
            )


def _tls_1_3(config, default_factory) -> ssl.SSLContext:
    context = default_factory()
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    return context
