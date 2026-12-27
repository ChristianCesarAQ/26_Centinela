"""Retira el acceso con Google: solo se admite el acceso con contraseña."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a9d3f6b1c8e4"
down_revision: str | Sequence[str] | None = "e4b7c8d1a2f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Una cuenta sin contraseña quedaría sin forma de acceder. Se detiene la migración en
    # lugar de decidir por el administrador si debe conservarse.
    orphans = (
        op.get_bind()
        .execute(sa.text("SELECT count(*) FROM users WHERE password_hash IS NULL"))
        .scalar_one()
    )
    if orphans:
        raise RuntimeError(
            f"Hay {orphans} cuenta(s) que solo acceden con Google. Asígnales una contraseña "
            "o elimínalas antes de actualizar."
        )
    op.alter_column("users", "password_hash", existing_type=sa.String(255), nullable=False)
    op.drop_table("oauth_login_attempts")
    op.drop_table("external_identities")
    op.drop_constraint("ck_auth_sessions_method", "auth_sessions", type_="check")
    op.drop_column("auth_sessions", "auth_method")


def downgrade() -> None:
    # Recupera la estructura, no las identidades eliminadas.
    op.add_column(
        "auth_sessions",
        sa.Column("auth_method", sa.String(16), server_default="password", nullable=False),
    )
    op.alter_column("auth_sessions", "auth_method", server_default=None)
    op.create_check_constraint(
        "ck_auth_sessions_method", "auth_sessions", "auth_method IN ('password', 'google')"
    )
    op.create_table(
        "external_identities",
        sa.Column("identity_id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.user_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("provider", "subject", name="uq_external_identity_subject"),
        sa.UniqueConstraint("user_id", "provider", name="uq_external_identity_user_provider"),
    )
    op.create_table(
        "oauth_login_attempts",
        sa.Column("state_hash", sa.String(64), primary_key=True),
        sa.Column("nonce", sa.String(64), nullable=False),
        sa.Column("code_verifier", sa.String(128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_oauth_login_attempts_expires_at", "oauth_login_attempts", ["expires_at"])
    op.alter_column("users", "password_hash", existing_type=sa.String(255), nullable=True)
