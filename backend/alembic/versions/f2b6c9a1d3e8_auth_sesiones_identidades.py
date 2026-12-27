"""Incorpora sesiones, identidades externas y bloqueo de cuentas."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f2b6c9a1d3e8"
down_revision: Union[str, Sequence[str], None] = "d7a3e5f1c2b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NOW = sa.text("now()")


def upgrade() -> None:
    # Compatible con los datos existentes: password_hash pasa a admitir nulos y las
    # columnas nuevas son opcionales o tienen valor por defecto.
    op.alter_column("users", "password_hash",
                    existing_type=sa.String(255), nullable=True)
    op.add_column("users", sa.Column(
        "failed_login_count", sa.Integer(), server_default="0", nullable=False))
    op.add_column("users", sa.Column(
        "locked_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column(
        "last_login_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "external_identities",
        sa.Column("identity_id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(),
                  sa.ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=NOW, nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("provider", "subject", name="uq_external_identity_subject"),
        sa.UniqueConstraint("user_id", "provider",
                            name="uq_external_identity_user_provider"),
    )

    op.create_table(
        "auth_sessions",
        sa.Column("session_id", sa.Uuid(), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("csrf_token", sa.String(64), nullable=False),
        sa.Column("user_id", sa.Integer(),
                  sa.ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("auth_method", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=NOW, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True),
                  server_default=NOW, nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("auth_method IN ('password', 'google')",
                           name="ck_auth_sessions_method"),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"])


def downgrade() -> None:
    # Operación destructiva: elimina las sesiones y las identidades externas.
    op.drop_table("auth_sessions")
    op.drop_table("external_identities")
    op.drop_column("users", "last_login_at")
    op.drop_column("users", "locked_until")
    op.drop_column("users", "failed_login_count")
    # Restaurar NOT NULL exige un valor para las cuentas sin contraseña. "!" no es un
    # hash Argon2 válido, por lo que ninguna contraseña puede verificarse contra él.
    op.execute("UPDATE users SET password_hash = '!' WHERE password_hash IS NULL")
    op.alter_column("users", "password_hash",
                    existing_type=sa.String(255), nullable=False)