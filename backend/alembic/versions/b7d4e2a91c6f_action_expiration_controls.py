"""Persiste la fecha de expiración de cada contención."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b7d4e2a91c6f"
down_revision: Union[str, Sequence[str], None] = "a6c2e9f4b1d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "actions",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Las contenciones activas reciben la expiración que ya les correspondía. Sin este
    # paso quedarían sin fecha y el proceso de TTL nunca las liberaría.
    op.execute(
        """
        UPDATE actions AS action
        SET expires_at = action.executed_at
            + make_interval(mins => decision.ttl_min)
        FROM policy_decisions AS decision
        WHERE action.decision_id = decision.decision_id
          AND action.status = 'executed'
          AND action.executed_at IS NOT NULL
          AND decision.ttl_min IS NOT NULL
        """
    )
    op.create_index(
        "ix_actions_status_expires",
        "actions",
        ["status", "expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_actions_status_expires", table_name="actions")
    op.drop_column("actions", "expires_at")
