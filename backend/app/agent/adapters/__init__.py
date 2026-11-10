"""Implementaciones concretas de los puertos usados por el orquestador.

Reúne adaptadores para inventario, modelo LLM, recuperación RAG, evaluación de
políticas y persistencia de análisis, permitiendo conectar el dominio con sus
dependencias externas sin acoplar la lógica del agente a sus SDK.
"""

from .inventory import PerCallHostInventory, PostgreSQLHostInventory, StaticHostInventory
from .llm import OpenAIChatModel
from .policy import PostgreSQLPolicyEvaluator
from .rag import KnowledgeBaseRetriever, UnavailableRetriever
from .recorder import (
    InMemoryAnalysisRecorder,
    LoggingAnalysisRecorder,
    PostgreSQLAnalysisRecorder,
)

__all__ = [
    "InMemoryAnalysisRecorder",
    "KnowledgeBaseRetriever",
    "LoggingAnalysisRecorder",
    "OpenAIChatModel",
    "PerCallHostInventory",
    "PostgreSQLAnalysisRecorder",
    "PostgreSQLHostInventory",
    "PostgreSQLPolicyEvaluator",
    "StaticHostInventory",
    "UnavailableRetriever",
]
