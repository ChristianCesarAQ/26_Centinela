"""Adaptador del RAG existente al puerto ContextRetriever"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..models import ContextDocument, RetrievedContext

if TYPE_CHECKING:  # importar app.rag carga chromadb; el grafo no lo necesita
    from app.rag import KnowledgeBase


class KnowledgeBaseRetriever:
    """Recibe la KnowledgeBase que main.py crea una sola vez al arrancar."""

    def __init__(self, knowledge_base: KnowledgeBase, top_k: int | None = None) -> None:
        self._knowledge_base = knowledge_base
        self._top_k = top_k

    def retrieve(self, query: str) -> RetrievedContext:
        result = self._knowledge_base.search(query, self._top_k)
        # Solo los documentos sobre el umbral: los descartados no llegan al modelo.
        return RetrievedContext(
            query=result.query,
            relevant=result.relevant,
            documents=tuple(
                ContextDocument(
                    doc_id=hit.doc_id,
                    title=hit.title,
                    kind=hit.kind,
                    rank=hit.rank,
                    semantic_similarity=hit.semantic_similarity,
                    text=hit.text,
                )
                for hit in result.results
            ),
        )


class UnavailableRetriever:
    """Permite que el grafo registre análisis degradados sin RAG."""

    def retrieve(self, query: str) -> RetrievedContext:
        raise ConnectionError("RAG no disponible")
