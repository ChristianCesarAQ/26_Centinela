"""Almacena de forma temporal los intentos de acceso con Google."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a6c2e9f4b1d7"
down_revision: str | Sequence[str] | None = "f2b6c9a1d3e8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "oauth_login_attempts",
        sa.Column("state_hash", sa.String(length=64), primary_key=True),
        sa.Column("nonce", sa.String(length=64), nullable=False),
        sa.Column("code_verifier", sa.String(length=128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_oauth_login_attempts_expires_at",
        "oauth_login_attempts",
        ["expires_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_oauth_login_attempts_expires_at",
        table_name="oauth_login_attempts",
    )
    op.drop_table("oauth_login_attempts")
