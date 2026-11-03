"""Registro del resultado del análisis, hasta que exista la bitácora en PostgreSQL"""

from __future__ import annotations

import logging

from ..models import AnalysisRecord


class LoggingAnalysisRecorder:
    """Escribe cada resultado como una línea JSON en el log del backend."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self._log = logger or logging.getLogger("app.agent.bitacora")

    def record(self, record: AnalysisRecord) -> None:
        self._log.info(record.model_dump_json())


class InMemoryAnalysisRecorder:
    """Guarda los resultados en una lista; útil para pruebas y demostraciones."""

    def __init__(self) -> None:
        self.records: list[AnalysisRecord] = []

    def record(self, record: AnalysisRecord) -> None:
        self.records.append(record)
