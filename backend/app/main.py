import logging
from sqlalchemy import text
from app.db.database import get_engine

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.rag import KnowledgeBase, RagConfig, SearchResult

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
