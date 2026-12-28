"""Añade a cada alerta los valores habituales con los que se compara."""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "a4c7e9b1d3f5"
down_revision: str | Sequence[str] | None = "d8f2b4c6a1e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nulo en las alertas anteriores: dependen del modelo que las generó y no se recalculan.
    op.add_column("alert_features", sa.Column("usual_max", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("alert_features", "usual_max")
