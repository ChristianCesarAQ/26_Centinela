"""Cola de análisis sobre PostgreSQL.

Una fila en ``analysis_jobs`` representa trabajo pendiente y se elimina al terminar. Al
tomar un trabajo se aplaza su próximo intento: si el proceso se interrumpe, el plazo
vence y otro lo retoma, sin necesidad de mantener una transacción abierta mientras
responde el modelo.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db.models import AnalysisJob

MAX_ATTEMPTS = 5
BACKOFF_BASE = timedelta(seconds=30)


@dataclass(frozen=True)
class Claim:
    alert_id: UUID
    attempt: int


def enqueue(session: Session, alert_id: UUID, now: datetime) -> None:
    session.add(AnalysisJob(alert_id=alert_id, attempts=0, next_attempt_at=now))
    session.flush()


def claim_next(session: Session, now: datetime, lease: timedelta) -> Claim | None:
    """Toma el trabajo vencido más antiguo que no esté reclamando otro proceso."""
    job = session.scalar(
        select(AnalysisJob)
        .where(AnalysisJob.next_attempt_at <= now)
        .order_by(AnalysisJob.next_attempt_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.attempts += 1
    job.next_attempt_at = now + lease
    session.flush()
    return Claim(alert_id=job.alert_id, attempt=job.attempts)


def finish(session: Session, alert_id: UUID) -> None:
    session.execute(delete(AnalysisJob).where(AnalysisJob.alert_id == alert_id))


def retry_later(session: Session, claim: Claim, now: datetime) -> None:
    """Programa el siguiente intento duplicando la espera en cada fallo.

    No tiene efecto si, vencido el plazo, otro proceso ya retomó el trabajo.
    """
    delay = BACKOFF_BASE * 2 ** (claim.attempt - 1)
    session.execute(
        update(AnalysisJob)
        .where(AnalysisJob.alert_id == claim.alert_id, AnalysisJob.attempts == claim.attempt)
        .values(next_attempt_at=now + delay)
    )
