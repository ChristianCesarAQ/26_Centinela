"""Añade el tipo de origen, la prioridad y los estados de las alertas escaladas."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c3a9e7d1f5b8"
down_revision: str | Sequence[str] | None = "b5e1d8c3f7a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = (
    "'received', 'pending_approval', 'approved', 'rejected', 'contained', 'reverted', "
    "'logged', 'analysis_failed'"
)
DECISIONS = "'autonomous', 'approval_required', 'log_only', 'rejected'"


def _set_checks(statuses: str, decisions: str) -> None:
    op.drop_constraint("ck_alerts_status", "alerts", type_="check")
    op.create_check_constraint("ck_alerts_status", "alerts", f"status IN ({statuses})")
    op.drop_constraint("ck_decisions_type", "policy_decisions", type_="check")
    op.create_check_constraint(
        "ck_decisions_type", "policy_decisions", f"decision_type IN ({decisions})"
    )


def upgrade() -> None:
    # Las alertas anteriores conservan el tipo nulo: el inventario pudo cambiar desde
    # entonces y deducirlo ahora atribuiría al origen una situación que no consta.
    op.add_column("alerts", sa.Column("origin_kind", sa.String(16), nullable=True))
    op.add_column(
        "alerts", sa.Column("priority", sa.String(16), nullable=False, server_default="normal")
    )
    op.create_check_constraint(
        "ck_alerts_origin_kind",
        "alerts",
        "origin_kind IN ('registered', 'protected', 'unregistered', 'external')",
    )
    op.create_check_constraint(
        "ck_alerts_priority", "alerts", "priority IN ('normal', 'high', 'critical')"
    )
    _set_checks(f"{STATUSES}, 'escalated', 'resolved'", f"{DECISIONS}, 'escalated'")
    # Las propuestas sin ejecutar tenían como objetivo el destino del ataque: aprobarlas ahora
    # aislaría a la víctima. Un administrador puede repetir su análisis desde el panel.
    op.execute(
        "INSERT INTO alert_status_history (alert_id, old_status, new_status, reason) "
        "SELECT alert_id, status, 'analysis_failed', "
        "'La propuesta anterior tenía como objetivo al equipo atacado' "
        "FROM alerts WHERE status IN ('pending_approval', 'approved')"
    )
    op.execute(
        "UPDATE alerts SET status = 'analysis_failed' "
        "WHERE status IN ('pending_approval', 'approved')"
    )


def downgrade() -> None:
    # El esquema anterior rechazaba las propuestas sobre equipos que no podían aislarse.
    op.execute("UPDATE alerts SET status = 'rejected' WHERE status IN ('escalated', 'resolved')")
    op.execute(
        "UPDATE policy_decisions SET decision_type = 'rejected' WHERE decision_type = 'escalated'"
    )
    _set_checks(STATUSES, DECISIONS)
    op.drop_column("alerts", "priority")
    op.drop_column("alerts", "origin_kind")
