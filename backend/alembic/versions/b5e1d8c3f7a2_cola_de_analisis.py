"""Añade la cola de análisis y el estado ``analysis_failed``."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b5e1d8c3f7a2"
down_revision: str | Sequence[str] | None = "a9d3f6b1c8e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = (
    "'received', 'pending_approval', 'approved', 'rejected', 'contained', 'reverted', 'logged'"
)


def _move(old: str, new: str, reason: str) -> None:
    op.execute(
        sa.text(
            "INSERT INTO alert_status_history (alert_id, old_status, new_status, reason) "
            "SELECT alert_id, :old, :new, :reason FROM alerts WHERE status = :old"
        ).bindparams(
            sa.bindparam("old", old, sa.String),
            sa.bindparam("new", new, sa.String),
            sa.bindparam("reason", reason, sa.String),
        )
    )
    op.execute(
        sa.text("UPDATE alerts SET status = :new WHERE status = :old").bindparams(old=old, new=new)
    )


def upgrade() -> None:
    op.create_table(
        "analysis_jobs",
        sa.Column(
            "alert_id",
            sa.Uuid(),
            sa.ForeignKey("alerts.alert_id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_analysis_jobs_next_attempt_at", "analysis_jobs", ["next_attempt_at"])
    op.drop_constraint("ck_alerts_status", "alerts", type_="check")
    op.create_check_constraint(
        "ck_alerts_status", "alerts", f"status IN ({STATUSES}, 'analysis_failed')"
    )
    # Hasta ahora, "received" solo persistía si el análisis había fallado. No se encolan:
    # la evidencia puede ser antigua, y repetirlo corresponde a un administrador.
    _move("received", "analysis_failed", "Análisis incompleto anterior a la cola de análisis")


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE alerts SET status = 'analysis_failed' "
            "WHERE alert_id IN (SELECT alert_id FROM analysis_jobs)"
        )
    )
    _move("analysis_failed", "received", "Reversión de la cola de análisis")
    op.drop_constraint("ck_alerts_status", "alerts", type_="check")
    op.create_check_constraint("ck_alerts_status", "alerts", f"status IN ({STATUSES})")
    op.drop_table("analysis_jobs")
