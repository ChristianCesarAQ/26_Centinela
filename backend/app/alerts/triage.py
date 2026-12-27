"""Clasificación previa que evita invocar al modelo cuando no aporta valor."""

from enum import StrEnum


class AlertDisposition(StrEnum):
    """Tratamiento de una alerta antes del análisis."""

    SUPPRESS = "suppress"
    LOG_ONLY = "log_only"
    ANALYZE = "analyze"


def classify_alert(
    anomaly_score: float,
    *,
    is_protected: bool,
    minimum_analysis_score: float,
) -> AlertDisposition:
    """Determina si la alerta se descarta, se registra o se analiza.

    ``is_protected`` se refiere al origen del tráfico y prevalece sobre el score.
    """
    if is_protected:
        return AlertDisposition.SUPPRESS
    if anomaly_score < minimum_analysis_score:
        return AlertDisposition.LOG_ONLY
    return AlertDisposition.ANALYZE
