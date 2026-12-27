"""Separa el origen del tráfico del equipo afectado en cada alerta.

``source_ip`` admite nulos porque las alertas anteriores no registraban el origen.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "e4b7c8d1a2f3"
down_revision: Union[str, Sequence[str], None] = "d2f3a5b7c9e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "alerts",
        sa.Column("source_ip", postgresql.INET(), nullable=True),
    )
    op.drop_constraint("uq_alerts_window", "alerts", type_="unique")
    op.create_unique_constraint(
        "uq_alerts_source_target_window",
        "alerts",
        ["sensor_id", "source_ip", "host_id", "window_start", "window_end"],
    )
    op.create_index("ix_alerts_source_ip", "alerts", ["source_ip"])


def downgrade() -> None:
    op.drop_index("ix_alerts_source_ip", table_name="alerts")
    op.drop_constraint(
        "uq_alerts_source_target_window",
        "alerts",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_alerts_window",
        "alerts",
        ["sensor_id", "host_id", "window_start", "window_end"],
    )
    op.drop_column("alerts", "source_ip")
