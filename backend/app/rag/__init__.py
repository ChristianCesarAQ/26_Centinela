"""RAG de Centinela-IA: recupera incidentes previos y políticas internas para el agente."""

from .config import RagConfig
from .knowledge_base import Hit, KnowledgeBase, SearchResult

__all__ = ["Hit", "KnowledgeBase", "RagConfig", "SearchResult"]
