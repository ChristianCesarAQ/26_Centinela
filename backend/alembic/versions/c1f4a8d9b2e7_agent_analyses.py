"""Persiste el resultado íntegro de cada análisis del agente."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c1f4a8d9b2e7"
down_revision: Union[str, Sequence[str], None] = "e8ba9f2a6f95"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "agent_analyses",
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("alert_id", sa.Uuid(), nullable=True),
        sa.Column("decision_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rag_available", sa.Boolean(), nullable=False),
        sa.Column("context_doc_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("model_confidence", sa.Float(), nullable=True),
        sa.Column("proposed_ttl_min", sa.Integer(), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("precedent_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("target_host_id", sa.Integer(), nullable=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("autonomous_actions_in_window", sa.Integer(), nullable=True),
        sa.Column("decision_type", sa.String(length=24), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column("decision_ttl_min", sa.Integer(), nullable=True),
        sa.Column("errors", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint(
            "status IN ('completed', 'failed', 'invalid_input')",
            name="ck_agent_analyses_status",
        ),
        sa.ForeignKeyConstraint(
            ["alert_id"], ["alerts.alert_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["decision_id"], ["policy_decisions.decision_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["target_host_id"], ["hosts.host_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("analysis_id"),
    )
    op.create_index(
        "ix_agent_analyses_alert_id", "agent_analyses", ["alert_id"], unique=False
    )
    op.create_index(
        "ix_agent_analyses_decision_id",
        "agent_analyses",
        ["decision_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_agent_analyses_decision_id", table_name="agent_analyses")
    op.drop_index("ix_agent_analyses_alert_id", table_name="agent_analyses")
    op.drop_table("agent_analyses")
