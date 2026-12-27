"""Distingue los hosts del inventario de las IP observadas en alertas."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d7a3e5f1c2b4"
down_revision: str | Sequence[str] | None = "c1f4a8d9b2e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "hosts",
        sa.Column(
            "is_registered",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("hosts", "is_registered")
