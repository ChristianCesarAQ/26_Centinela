from enum import StrEnum


class AlertDisposition(StrEnum):
    SUPPRESS = "suppress"
    LOG_ONLY = "log_only"
    ANALYZE = "analyze"


def classify_alert(
    anomaly_score: float,
    *,
    is_protected: bool,
    minimum_analysis_score: float,
) -> AlertDisposition:
    if is_protected:
        return AlertDisposition.SUPPRESS
    if anomaly_score < minimum_analysis_score:
        return AlertDisposition.LOG_ONLY
    return AlertDisposition.ANALYZE
