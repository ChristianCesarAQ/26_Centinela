"""API del servicio de contención.

``POST /orders`` es la única vía para modificar la red y exige una orden firmada. Las
consultas no llevan firma: solo el backend comparte red con este servicio.
"""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from config import Settings
from inventory import load_limits
from mechanism import DockerNetworks, MechanismError
from orders import InvalidOrder, OrderVerifier
from perimeter import PerimeterFirewall
from registry import Containment, Registry
from service import ContainmentService, OrderRejected, UnknownContainment
from witness import Anchor, AnchorConflict, Witness

logging.basicConfig(level=logging.WARNING, format="%(levelname)s:     %(name)s - %(message)s")
logging.getLogger("containment").setLevel(logging.INFO)
log = logging.getLogger("containment.api")

REVIEW_INTERVAL_S = 5
DOCKER_TIMEOUT_S = 10


class SignedOrder(BaseModel):
    order: str = Field(max_length=2048)


class ServiceStatus(BaseModel):
    simulated: bool


class AnchorList(BaseModel):
    anchors: list[Anchor]


def docker_connector(url: str):
    client = None

    def connect():
        # Diferida: con la contención simulada no se necesita Docker.
        nonlocal client
        if client is None:
            import docker

            client = docker.APIClient(base_url=url, version="auto", timeout=DOCKER_TIMEOUT_S)
        return client

    return connect


def build_service(settings: Settings) -> ContainmentService:
    return ContainmentService(
        Registry(settings.registry_path),
        {
            "isolate": DockerNetworks(
                docker_connector(settings.docker_url),
                settings.corporate_network,
                settings.quarantine_network,
            ),
            "block": PerimeterFirewall(settings.firewall_socket),
        },
        load_limits(settings.inventory_path, settings.internal_networks),
        simulate=settings.dry_run,
    )


def _review_until(stop: threading.Event, service: ContainmentService) -> None:
    while not stop.is_set():
        try:
            service.review()
        except Exception:
            # Detener la revisión dejaría equipos aislados sin fecha de salida.
            log.exception("Falló la revisión de las contenciones")
        stop.wait(REVIEW_INTERVAL_S)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings()
    app.state.verifier = OrderVerifier(settings.public_key_path.read_bytes())
    app.state.service = build_service(settings)
    app.state.witness = Witness(settings.registry_path)
    stop = threading.Event()
    reviewer = threading.Thread(target=_review_until, args=(stop, app.state.service), daemon=True)
    reviewer.start()
    log.info("Contención %s", "simulada" if settings.dry_run else "real")
    yield
    stop.set()
    reviewer.join(DOCKER_TIMEOUT_S)


app = FastAPI(title="Centinela-IA: contención", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.get("/status")
def status(request: Request) -> ServiceStatus:
    return ServiceStatus(simulated=request.app.state.service.simulate)


@app.post("/orders")
def execute(body: SignedOrder, request: Request) -> Containment:
    try:
        order = request.app.state.verifier.verify(body.order)
    except InvalidOrder as error:
        log.warning("Orden rechazada: %s", error)
        raise HTTPException(status_code=403, detail=str(error)) from error
    try:
        return request.app.state.service.apply(order)
    except OrderRejected as error:
        log.warning("Orden rechazada: %s", error)
        raise HTTPException(status_code=409, detail=str(error)) from error
    except UnknownContainment as error:
        raise HTTPException(status_code=404, detail="Contención desconocida") from error
    except MechanismError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.get("/containments/{containment_id}")
def read(containment_id: str, request: Request) -> Containment:
    try:
        return request.app.state.service.get(containment_id)
    except UnknownContainment as error:
        raise HTTPException(status_code=404, detail="Contención desconocida") from error


@app.post("/audit/anchors")
def record_anchor(anchor: Anchor, request: Request) -> Anchor:
    try:
        request.app.state.witness.record(anchor)
    except AnchorConflict as error:
        log.error("%s", error)
        raise HTTPException(status_code=409, detail=str(error)) from error
    return anchor


@app.get("/audit/anchors")
def list_anchors(request: Request) -> AnchorList:
    return AnchorList(anchors=request.app.state.witness.anchors())
