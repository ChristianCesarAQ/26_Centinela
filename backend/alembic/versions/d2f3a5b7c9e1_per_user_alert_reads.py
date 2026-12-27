"""Registra qué alertas ha leído cada usuario."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d2f3a5b7c9e1"
down_revision: Union[str, Sequence[str], None] = "b7d4e2a91c6f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "alert_reads",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("alert_id", sa.Uuid(), nullable=False),
        sa.Column(
            "read_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.user_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["alert_id"], ["alerts.alert_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "alert_id"),
    )
    op.create_index("ix_alert_reads_alert_id", "alert_reads", ["alert_id"])


def downgrade() -> None:
    op.drop_index("ix_alert_reads_alert_id", table_name="alert_reads")
    op.drop_table("alert_reads")
