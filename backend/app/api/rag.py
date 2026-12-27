"""Consulta de la base de conocimiento."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from app.auth.dependencies import require_user
from app.rag import KnowledgeBase, SearchResult

router = APIRouter()


class RagQuery(BaseModel):
    text: str = Field(
        min_length=3,
        max_length=2000,
        description="Descripción de la anomalía o pregunta en lenguaje natural",
        examples=[
            "El host 172.18.0.7 contactó 130 puertos distintos de 1 IP destino en una "
            "ventana de 10 segundos. Envió 130 paquetes SYN y no recibió ninguna respuesta "
            "SYN-ACK. Score de anomalía: 0.81 (alto)."
        ],
    )
    top_k: int | None = Field(
        default=None, ge=1, le=10, description="Documentos a devolver (por defecto 3)"
    )

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("La consulta no puede estar vacía")
        return value


def _knowledge_base(request: Request) -> KnowledgeBase:
    kb = request.app.state.kb
    if kb is None:
        raise HTTPException(
            status_code=503,
            detail="RAG no disponible temporalmente",
        )
    return kb


@router.post("/rag/query", response_model=SearchResult, dependencies=[Depends(require_user)])
def rag_query(query: RagQuery, kb: KnowledgeBase = Depends(_knowledge_base)):
    """Busca incidentes previos y políticas relacionados con el texto (búsqueda híbrida)."""
    return kb.search(query.text, query.top_k)


@router.get("/rag/status", dependencies=[Depends(require_user)])
def rag_status(request: Request):
    """Estado de la base de conocimiento: modelo, documentos, índice y parámetros."""
    kb = request.app.state.kb
    if kb is None:
        return {"available": False, "error": "RAG no disponible temporalmente"}
    return {"available": True, **kb.status()}
