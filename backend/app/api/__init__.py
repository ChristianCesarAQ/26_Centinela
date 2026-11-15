"""API operativa de consulta y revisión de incidentes."""

from .knowledge import router as knowledge_router
from .routes import router

__all__ = ["knowledge_router", "router"]
