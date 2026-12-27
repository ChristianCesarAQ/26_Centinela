"""Adaptadores de la base de conocimiento al puerto ``ContextRetriever``."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..models import ContextDocument, RetrievedContext

if TYPE_CHECKING:  # importar app.rag carga ChromaDB, innecesario en ejecución
    from app.rag import KnowledgeBase


class KnowledgeBaseRetriever:
    """Consulta la instancia de ``KnowledgeBase`` compartida por toda la aplicación."""

    def __init__(self, knowledge_base: KnowledgeBase, top_k: int | None = None) -> None:
        self._knowledge_base = knowledge_base
        self._top_k = top_k

    def retrieve(self, query: str) -> RetrievedContext:
        result = self._knowledge_base.search(query, self._top_k)
        # Los documentos bajo el umbral se excluyen: un precedente poco relacionado
        # induciría al modelo a comparar con un caso que no corresponde.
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
    """Sustituye al RAG cuando no pudo iniciarse.

    Al fallar en cada consulta activa el modo degradado del grafo, que limita la
    confianza y lo deja reflejado en el resultado.
    """

    def retrieve(self, query: str) -> RetrievedContext:
        raise ConnectionError("RAG no disponible")
