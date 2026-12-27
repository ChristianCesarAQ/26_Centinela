"""Rutas HTTP de la aplicación."""

from .health import router as health_router
from .ingest import router as ingest_router
from .knowledge import router as knowledge_router
from .rag import router as rag_router
from .routes import router

__all__ = ["health_router", "ingest_router", "knowledge_router", "rag_router", "router"]
