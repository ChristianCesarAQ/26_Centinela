"""Añade el número de conexiones fallidas a las métricas de cada alerta."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d8f2b4c6a1e7"
down_revision: str | Sequence[str] | None = "c3a9e7d1f5b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nulo en las alertas anteriores: el sensor no lo medía.
    op.add_column("alert_features", sa.Column("failed_connections", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_alert_features_failed_connections", "alert_features", "failed_connections >= 0"
    )


def downgrade() -> None:
    op.drop_constraint("ck_alert_features_failed_connections", "alert_features", type_="check")
    op.drop_column("alert_features", "failed_connections")
