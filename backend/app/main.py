"""Punto de entrada de la API: ciclo de vida, salud, ingesta de alertas y RAG."""

import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4


from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import desc, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent import AgentDependencies, AlertAgent
from app.agent.models import AnalysisRecord, AnalysisStatus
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
from app.alerts.triage import AlertDisposition, classify_alert
from app.policy import DecisionType, PolicyConfig
from app.db.models import Host, PolicyDecision, Sensor
from app.mcp import (
    ActionAuthorizationError,
    ActionExecutionError,
    CommandSigner,
    SignedCommandExecutor,
    create_signed_action,
    execute_persisted_action,
    quarantine_executor_from_env,
)
from app.api import knowledge_router, router as api_router
from app.auth import auth_router
from app.auth.config import load_settings
from app.auth.dependencies import require_sensor, require_user

logging.basicConfig(level=logging.WARNING,
                    format="%(levelname)s:     %(name)s - %(message)s")
logging.getLogger("app").setLevel(logging.INFO)
log = logging.getLogger("app.main")
POLICY_CONFIG = PolicyConfig()


def build_knowledge_base() -> KnowledgeBase:
    return KnowledgeBase(RagConfig.from_env())


@asynccontextmanager
async def lifespan(app: FastAPI):
    # El modelo y el índice se cargan una única vez. Un fallo del RAG no impide el
    # arranque: las rutas de consulta responden 503 y el agente analiza sin contexto,
    # con la confianza limitada. La causa queda en el registro, no en la respuesta.
    app.state.kb = None
    app.state.rag_error = None
    try:
        app.state.kb = build_knowledge_base()
    except Exception as e:
        app.state.rag_error = f"{type(e).__name__}: {e}"
        log.exception("No se pudo iniciar la base de conocimiento (RAG)")
    yield


app = FastAPI(title="Centinela-IA", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(load_settings().allowed_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)
app.include_router(api_router)
app.include_router(knowledge_router)
app.include_router(auth_router)

@app.get("/health")
def health():
    """Sonda de vida: el proceso HTTP atiende peticiones, sin evaluar dependencias."""
    return {"status": "ok"}


@app.get("/health/ready")
def readiness():
    """Sonda de disponibilidad: PostgreSQL acepta conexiones."""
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
    action_status: str | None = None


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
            policy=PostgreSQLPolicyEvaluator(session, config=POLICY_CONFIG),
            inventory=PerCallHostInventory(lambda: Session(get_engine())),
            recorder=PostgreSQLAnalysisRecorder(session),
        )
    )


def _build_mcp_executor(signer: CommandSigner) -> SignedCommandExecutor:
    docker_client = None
    if os.environ.get("MCP_DRY_RUN", "true").strip().casefold() != "true":
        import docker

        try:
            docker_client = docker.from_env()
        except docker.errors.DockerException as error:
            raise ValueError("Docker no está disponible para la contención MCP") from error
    return SignedCommandExecutor(
        signer,
        quarantine_executor_from_env(docker_client),
    )


def _execute_containment(
    session: Session,
    alert: AnomalyAlert,
    signer: CommandSigner,
    executor: SignedCommandExecutor,
) -> str:
    """Firma y ejecuta la contención de la última decisión registrada para la alerta."""
    decision_id = session.scalar(
        select(PolicyDecision.decision_id)
        .where(PolicyDecision.alert_id == alert.alert_id)
        .order_by(desc(PolicyDecision.decision_id))
        .limit(1)
    )
    if decision_id is None:
        raise RuntimeError("La decisión autónoma no quedó persistida")
    _, signed_command = create_signed_action(session, decision_id, signer)
    try:
        execute_persisted_action(session, signed_command, executor)
    except ActionExecutionError:
        # La acción ya consta como failed. No se propaga el error para que el llamador
        # confirme la transacción y el intento fallido quede auditado.
        log.exception("Falló la contención de la alerta %s", alert.alert_id)
        return "failed"
    return "executed"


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


def _register_alert(session: Session, alert: AnomalyAlert) -> AnomalyAlert:
    """Persiste la alerta o retoma la existente si su análisis anterior falló."""
    if save_alert(session, alert):
        return alert
    retry_id = find_retryable_alert_id(session, alert)
    if retry_id is None:
        raise HTTPException(
            status_code=409,
            detail="La alerta ya existe o duplica una ventana procesada",
        )
    # La identidad de una alerta es su ventana, no su UUID: un reenvío puede traer otro
    # identificador y debe continuar sobre el registro original.
    return alert.model_copy(update={"alert_id": retry_id})


@app.post("/alerts", response_model=AlertProcessingResponse,
dependencies=[Depends(require_sensor)],
responses={204: {"description": "Alerta suprimida por pertenecer a un host protegido."}})

def create_alert(alert: AnomalyAlert = Depends(_alert_from_body)):
    """Procesa una alerta del sensor: clasificación, análisis, decisión y contención.

    Se descartan sin registrarse las alertas dirigidas a un host protegido o no
    registrado y las originadas por un host protegido. Las que no alcanzan el umbral de
    análisis se registran sin consultar al modelo. El resto pasa por el agente y el motor
    de políticas, y solo una decisión autónoma desencadena la contención dentro de la
    misma petición.
    """
    try:
        with Session(get_engine()) as inventory_session:
            sensor_id = inventory_session.scalar(
                select(Sensor.sensor_id).where(
                    Sensor.name == alert.sensor_id,
                    Sensor.is_active.is_(True),
                )
            )
            if sensor_id is None:
                raise HTTPException(
                    status_code=422,
                    detail=f"Sensor no registrado o inactivo: {alert.sensor_id}",
                )
            target_host = inventory_session.scalar(
                select(Host).where(
                    Host.ip_address == alert.target_ip,
                    Host.is_registered.is_(True),
                )
            )
            registered_source = inventory_session.scalar(
                select(Host).where(
                    Host.ip_address == alert.source_ip,
                    Host.is_registered.is_(True),
                )
            )
    except SQLAlchemyError:
        log.exception("No se pudo consultar la lista de hosts protegidos")
        raise HTTPException(status_code=503, detail="Inventario no disponible")
    if target_host is None or target_host.is_protected:
        log.info(
            "Alerta suprimida: el destino no es un host registrado no protegido (%s)",
            alert.target_ip,
        )
        return Response(status_code=204)
    disposition = classify_alert(
        alert.anomaly_score,
        is_protected=registered_source is not None and registered_source.is_protected,
        minimum_analysis_score=POLICY_CONFIG.medium_score_min,
    )
    if disposition is AlertDisposition.SUPPRESS:
        log.info(
            "Alerta de origen protegido omitida antes del análisis: %s",
            registered_source.hostname if registered_source else alert.source_ip,
        )
        return Response(status_code=204)

    if disposition is AlertDisposition.LOG_ONLY:
        now = datetime.now(timezone.utc)
        reason = (
            f"Score de anomalía {alert.anomaly_score:.2f} inferior al umbral "
            f"{POLICY_CONFIG.medium_score_min:.2f}; se registra sin invocar el LLM."
        )
        try:
            with Session(get_engine()) as session:
                with session.begin():
                    alert = _register_alert(session, alert)
                    record = AnalysisRecord(
                        analysis_id=uuid4(),
                        alert_id=alert.alert_id,
                        status=AnalysisStatus.COMPLETED,
                        started_at=now,
                        finished_at=now,
                        host_ip=alert.target_ip,
                        host_name=target_host.hostname,
                        anomaly_score=alert.anomaly_score,
                        action="quarantine_host",
                        confidence=0.0,
                        rationale=reason,
                        decision_type=DecisionType.LOG_ONLY,
                        decision_reason=reason,
                        target_host_id=None,
                        evaluated_at=now,
                        autonomous_actions_in_window=0,
                    )
                    PostgreSQLAnalysisRecorder(session).record(record)
                return AlertProcessingResponse(
                    alert_id=str(alert.alert_id),
                    analysis_id=str(record.analysis_id),
                    analysis_status=record.status.value,
                    decision_type=record.decision_type.value,
                    alert_status="logged",
                )
        except UnknownSensorError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except HTTPException:
            raise
        except SQLAlchemyError:
            log.exception("Error de persistencia al registrar alerta de score bajo")
            raise HTTPException(status_code=503, detail="Persistencia no disponible")

    action_status = None
    try:
        with Session(get_engine()) as session:
            try:
                agent = _build_alert_agent(session)
            except ValueError as error:
                log.error("Configuración inválida para procesar alerta: %s", error)
                raise HTTPException(status_code=503, detail="Agente no disponible") from error
            # La firma y el ejecutor se comprueban antes de persistir: así ninguna
            # decisión autónoma queda registrada sin medios para ejecutarla.
            try:
                signer = CommandSigner.from_env()
                executor = _build_mcp_executor(signer)
            except (ValueError, OSError) as error:
                log.error("Configuración MCP inválida para procesar alerta: %s", error)
                raise HTTPException(
                    status_code=503, detail="Contención MCP no disponible") from error
            # La alerta se confirma antes de invocar al modelo para no mantener abierta
            # una transacción durante una llamada externa de varios segundos.
            with session.begin():
                alert = _register_alert(session, alert)
            record = agent.analyze(alert)
            if record.decision_type == DecisionType.AUTONOMOUS:
                action_status = _execute_containment(session, alert, signer, executor)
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
                action_status=action_status,
            )
            session.commit()
        if action_status == "failed":
            raise HTTPException(
                status_code=503,
                detail="La decisión fue autorizada, pero la contención falló",
            )
        return response
    except UnknownSensorError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except HTTPException:
        raise
    except InvalidAlertTransition as error:
        # Un análisis concurrente de la misma alerta registró antes su decisión.
        raise HTTPException(status_code=409, detail="La alerta ya fue procesada") from error
    except ActionAuthorizationError as error:
        log.error("Acción de contención no autorizada: %s", error)
        raise HTTPException(
            status_code=409, detail="La decisión no admite una acción de contención") from error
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


@app.post("/rag/query", response_model=SearchResult, dependencies=[Depends(require_user)])
def rag_query(query: RagQuery):
    """Busca incidentes previos y políticas relacionados con el texto (búsqueda híbrida)."""
    return _knowledge_base().search(query.text, query.top_k)


@app.get("/rag/status", dependencies=[Depends(require_user)])
def rag_status():
    """Estado de la base de conocimiento: modelo, documentos, índice y parámetros."""
    if app.state.kb is None:
        return {"available": False, "error": "RAG no disponible temporalmente"}
    return {"available": True, **app.state.kb.status()}
