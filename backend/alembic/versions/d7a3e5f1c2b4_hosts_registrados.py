"""Distingue los hosts del inventario de las IP observadas en alertas."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d7a3e5f1c2b4"
down_revision: Union[str, Sequence[str], None] = "c1f4a8d9b2e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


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
