import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent import AgentDependencies, AlertAgent
from app.agent.adapters import (
    KnowledgeBaseRetriever,
    OpenAIChatModel,
    PerCallHostInventory,
    PostgreSQLAnalysisRecorder,
    PostgreSQLPolicyEvaluator,
    UnavailableRetriever,
)
from app.db.database import get_engine
from app.db.repository import (
    InvalidAlertTransition,
    UnknownSensorError,
    find_retryable_alert_id,
    save_alert,
)
from app.rag import KnowledgeBase, RagConfig, SearchResult
from app.alerts import AnomalyAlert

logging.basicConfig(level=logging.WARNING,
                    format="%(levelname)s:     %(name)s - %(message)s")
logging.getLogger("app").setLevel(logging.INFO)
log = logging.getLogger("app.main")


def build_knowledge_base() -> KnowledgeBase:
    return KnowledgeBase(RagConfig.from_env())


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Se carga una sola vez al arrancar (modelo + índice). Si falla, el resto del
    # backend sigue funcionando y /rag/* responde 503 explicando la causa.
    app.state.kb = None
    app.state.rag_error = None
    try:
        app.state.kb = build_knowledge_base()
    except Exception as e:
        app.state.rag_error = f"{type(e).__name__}: {e}"
        log.exception("No se pudo iniciar la base de conocimiento (RAG)")
    yield


app = FastAPI(title="Centinela-IA", lifespan=lifespan)


@app.get("/health")
def health():
    """Health check de vida: confirma q proceso HTTP está funcionando"""
    return {"status": "ok"}


@app.get("/health/ready")
def readiness():
    """Readiness check: confirma que la base de datos acepta conexiones"""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        log.exception("Fallo la conexión a la base de datos")
        raise HTTPException(
            status_code=503, detail="Base de datos no disponible")
    return {"status": "ready"}


class AlertProcessingResponse(BaseModel):
    alert_id: str
    analysis_id: str
    analysis_status: str
    decision_type: str | None
    alert_status: str


def _build_alert_agent(session: Session) -> AlertAgent:
    retriever = (
        KnowledgeBaseRetriever(app.state.kb)
        if app.state.kb is not None
        else UnavailableRetriever()
    )
    return AlertAgent(
        AgentDependencies(
            retriever=retriever,
            model=OpenAIChatModel.from_env(),
            policy=PostgreSQLPolicyEvaluator(session),
            inventory=PerCallHostInventory(lambda: Session(get_engine())),
            recorder=PostgreSQLAnalysisRecorder(session),
        )
    )


async def _alert_from_body(request: Request) -> AnomalyAlert:
    # AnomalyAlert es estricto: FastAPI lo validaría ya decodificado y rechazaría
    # las fechas ISO. Validado desde JSON, el modo estricto sí las acepta.
    try:
        return AnomalyAlert.model_validate_json(await request.body())
    except ValidationError as error:
        raise HTTPException(
            status_code=422,
            detail=error.errors(include_url=False, include_input=False, include_context=False),
        ) from error


def _register_alert(session: Session, alert: AnomalyAlert) -> AnomalyAlert:
    """Guarda una alerta nueva o recupera la que quedó con un análisis fallido."""
    if save_alert(session, alert):
        return alert
    retry_id = find_retryable_alert_id(session, alert)
    if retry_id is None:
        raise HTTPException(
            status_code=409,
            detail="La alerta ya existe o duplica una ventana procesada",
        )
    # Un reenvío puede traer otro UUID para la misma ventana.
    return alert.model_copy(update={"alert_id": retry_id})


@app.post("/alerts", response_model=AlertProcessingResponse)
def create_alert(alert: AnomalyAlert = Depends(_alert_from_body)):
    """Guarda la alerta, la analiza y registra el resultado."""
    try:
        with Session(get_engine()) as session:
            try:
                agent = _build_alert_agent(session)
            except ValueError as error:
                log.error("Configuración inválida para procesar alerta: %s", error)
                raise HTTPException(status_code=503, detail="Agente no disponible") from error
            # Se confirma antes de llamar al modelo para no retener una conexión
            # durante esa llamada.
            with session.begin():
                alert = _register_alert(session, alert)
            record = agent.analyze(alert)
            stored_status = session.scalar(
                text("SELECT status FROM alerts WHERE alert_id = :alert_id"),
                {"alert_id": str(alert.alert_id)},
            )
            if stored_status is None:
                raise RuntimeError("La alerta no quedó disponible tras procesarla")
            response = AlertProcessingResponse(
                alert_id=str(alert.alert_id),
                analysis_id=str(record.analysis_id),
                analysis_status=record.status.value,
                decision_type=(
                    record.decision_type.value if record.decision_type else None
                ),
                alert_status=stored_status,
            )
            session.commit()
        return response
    except UnknownSensorError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except HTTPException:
        raise
    except InvalidAlertTransition as error:
        # Otro análisis simultáneo de la misma alerta terminó primero.
        raise HTTPException(status_code=409, detail="La alerta ya fue procesada") from error
    except SQLAlchemyError:
        log.exception("Error de persistencia al procesar alerta")
        raise HTTPException(status_code=503, detail="Persistencia no disponible")


class RagQuery(BaseModel):
    text: str = Field(
        min_length=3, max_length=2000,
        description="Descripción de la anomalía o pregunta en lenguaje natural",
        examples=["El host 172.18.0.7 contactó 130 puertos distintos de 1 IP destino en una "
                  "ventana de 10 segundos. Envió 130 paquetes SYN y no recibió ninguna respuesta "
                  "SYN-ACK. Score de anomalía: 0.81 (alto)."],
    )
    top_k: int | None = Field(
        default=None, ge=1, le=10, description="Documentos a devolver (por defecto 3)")

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("La consulta no puede estar vacía")
        return value


def _knowledge_base() -> KnowledgeBase:
    kb = app.state.kb
    if kb is None:
        raise HTTPException(
            status_code=503,
            detail="RAG no disponible temporalmente",
        )
    return kb


@app.post("/rag/query", response_model=SearchResult)
def rag_query(query: RagQuery):
    """Busca incidentes previos y políticas relacionados con el texto (búsqueda híbrida)."""
    return _knowledge_base().search(query.text, query.top_k)


@app.get("/rag/status")
def rag_status():
    """Estado de la base de conocimiento: modelo, documentos, índice y parámetros."""
    if app.state.kb is None:
        return {"available": False, "error": "RAG no disponible temporalmente"}
    return {"available": True, **app.state.kb.status()}
