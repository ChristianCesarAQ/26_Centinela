"""Punto de entrada de la API: ciclo de vida y registro de rutas."""

import logging
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.agent.adapters import OpenAIChatModel
from app.alerts.processor import AlertProcessor
from app.api import SensorServer, health_router, knowledge_router, rag_router
from app.api import router as api_router
from app.audit import AuditWitness
from app.auth import auth_router
from app.config import AgentSettings, AuthSettings, SensorServerSettings
from app.containment import ContainmentMonitor
from app.db.database import get_engine
from app.rag import KnowledgeBase, RagConfig

logging.basicConfig(level=logging.WARNING, format="%(levelname)s:     %(name)s - %(message)s")
logging.getLogger("app").setLevel(logging.INFO)
log = logging.getLogger("app.main")

# Margen sobre la duración máxima de la consulta al modelo: cubre el RAG y la persistencia.
ANALYSIS_MARGIN = timedelta(minutes=1)


def build_knowledge_base() -> KnowledgeBase:
    return KnowledgeBase(RagConfig.from_env())


def build_processor(knowledge_base: KnowledgeBase | None) -> AlertProcessor:
    settings = AgentSettings()
    return AlertProcessor(
        lambda: Session(get_engine()),
        knowledge_base=knowledge_base,
        model=OpenAIChatModel.from_env() if settings.enabled else None,
        lease=timedelta(seconds=settings.max_duration_s) + ANALYSIS_MARGIN,
    )


def build_sensor_server() -> SensorServer:
    settings = SensorServerSettings()
    return SensorServer(settings.certificate_path, settings.private_key_path)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # El modelo y el índice se cargan una única vez. Un fallo del RAG no impide el
    # arranque: las rutas de consulta responden 503 y el agente analiza sin contexto,
    # con la confianza limitada. La causa queda en el registro, no en la respuesta.
    app.state.kb = None
    try:
        app.state.kb = build_knowledge_base()
    except Exception:
        log.exception("No se pudo iniciar la base de conocimiento (RAG)")
    processor = build_processor(app.state.kb)
    monitor = ContainmentMonitor(lambda: Session(get_engine()))
    witness = AuditWitness(lambda: Session(get_engine()))
    sensors = build_sensor_server()
    processor.start()
    monitor.start()
    witness.start()
    sensors.start()
    yield
    sensors.stop()
    witness.stop()
    monitor.stop()
    processor.stop()


app = FastAPI(title="Centinela-IA", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(AuthSettings().allowed_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)
for router in (
    health_router,
    rag_router,
    api_router,
    knowledge_router,
    auth_router,
):
    app.include_router(router)
