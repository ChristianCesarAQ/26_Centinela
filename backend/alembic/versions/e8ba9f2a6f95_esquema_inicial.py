"""Esquema inicial.

Revision ID: e8ba9f2a6f95
Revises:
Create Date: 2026-11-03 17:02:58.368016

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e8ba9f2a6f95"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "hosts",
        sa.Column("host_id", sa.Integer(), nullable=False),
        sa.Column("ip_address", postgresql.INET(), nullable=False),
        sa.Column("hostname", sa.String(length=255), nullable=True),
        sa.Column("is_protected", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("first_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("host_id"),
        sa.UniqueConstraint("hostname"),
        sa.UniqueConstraint("ip_address"),
    )
    op.create_table(
        "sensors",
        sa.Column("sensor_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("interface", sa.String(length=64), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("sensor_id"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "users",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("role IN ('admin', 'analyst')", name="ck_users_role"),
        sa.PrimaryKeyConstraint("user_id"),
        sa.UniqueConstraint("email"),
        sa.UniqueConstraint("username"),
    )
    op.create_table(
        "alerts",
        sa.Column("alert_id", sa.Uuid(), nullable=False),
        sa.Column("sensor_id", sa.Integer(), nullable=False),
        sa.Column("host_id", sa.Integer(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("anomaly_score", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="received", nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("anomaly_score >= 0 AND anomaly_score <= 1", name="ck_alerts_score"),
        sa.CheckConstraint(
            "observed_at >= window_start AND observed_at <= window_end",
            name="ck_alerts_observed_in_window",
        ),
        sa.CheckConstraint(
            "status IN ('received', 'pending_approval', 'approved', 'rejected', 'contained', 'reverted', 'logged')",
            name="ck_alerts_status",
        ),
        sa.CheckConstraint("window_end > window_start", name="ck_alerts_window"),
        sa.ForeignKeyConstraint(["host_id"], ["hosts.host_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["sensor_id"], ["sensors.sensor_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("alert_id"),
        sa.UniqueConstraint(
            "sensor_id", "host_id", "window_start", "window_end", name="uq_alerts_window"
        ),
    )
    op.create_index("ix_alerts_host_id", "alerts", ["host_id"], unique=False)
    op.create_index("ix_alerts_observed_at", "alerts", ["observed_at"], unique=False)
    op.create_index("ix_alerts_sensor_id", "alerts", ["sensor_id"], unique=False)
    op.create_table(
        "alert_status_history",
        sa.Column("history_id", sa.Integer(), nullable=False),
        sa.Column("alert_id", sa.Uuid(), nullable=False),
        sa.Column("old_status", sa.String(length=24), nullable=True),
        sa.Column("new_status", sa.String(length=24), nullable=False),
        sa.Column("changed_by", sa.Integer(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["alert_id"], ["alerts.alert_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["changed_by"], ["users.user_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("history_id"),
    )
    op.create_index(
        "ix_alert_status_history_alert_changed",
        "alert_status_history",
        ["alert_id", "changed_at"],
        unique=False,
    )
    op.create_table(
        "audit_events",
        sa.Column("audit_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=False),
        sa.Column("details_ciphertext", sa.LargeBinary(), nullable=True),
        sa.Column("details_nonce", sa.LargeBinary(), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.user_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("audit_id"),
    )
    op.create_index(
        "ix_audit_events_entity", "audit_events", ["entity_type", "entity_id"], unique=False
    )
    op.create_index("ix_audit_events_occurred_at", "audit_events", ["occurred_at"], unique=False)
    op.create_index("ix_audit_events_user_id", "audit_events", ["user_id"], unique=False)
    op.create_table(
        "alert_features",
        sa.Column("alert_id", sa.Uuid(), nullable=False),
        sa.Column("dst_ports_distinct", sa.Integer(), nullable=False),
        sa.Column("dst_ips_distinct", sa.Integer(), nullable=False),
        sa.Column("syn_count", sa.Integer(), nullable=False),
        sa.Column("syn_ack_ratio", sa.Float(), nullable=False),
        sa.Column("pkt_count", sa.Integer(), nullable=False),
        sa.Column("mean_pkt_size", sa.Float(), nullable=False),
        sa.CheckConstraint(
            "dst_ports_distinct >= 0 AND dst_ips_distinct >= 0 AND syn_count >= 0 AND syn_ack_ratio >= 0 AND pkt_count >= 0 AND mean_pkt_size >= 0",
            name="ck_alert_features_non_negative",
        ),
        sa.ForeignKeyConstraint(["alert_id"], ["alerts.alert_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("alert_id"),
    )
    op.create_table(
        "policy_decisions",
        sa.Column("decision_id", sa.Integer(), nullable=False),
        sa.Column("alert_id", sa.Uuid(), nullable=False),
        sa.Column("target_host_id", sa.Integer(), nullable=True),
        sa.Column("proposed_action", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("reversible", sa.Boolean(), nullable=False),
        sa.Column("ttl_min", sa.Integer(), nullable=True),
        sa.Column("decision_type", sa.String(length=24), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "evaluated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("autonomous_actions_in_window", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "decision_type IN ('autonomous', 'approval_required', 'log_only', 'rejected')",
            name="ck_decisions_type",
        ),
        sa.CheckConstraint("autonomous_actions_in_window >= 0", name="ck_decisions_count"),
        sa.ForeignKeyConstraint(["alert_id"], ["alerts.alert_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["target_host_id"], ["hosts.host_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("decision_id"),
    )
    op.create_index("ix_policy_decisions_alert_id", "policy_decisions", ["alert_id"], unique=False)
    op.create_index(
        "ix_policy_decisions_target_host_id", "policy_decisions", ["target_host_id"], unique=False
    )
    op.create_index(
        "ix_policy_decisions_type_evaluated",
        "policy_decisions",
        ["decision_type", "evaluated_at"],
        unique=False,
    )
    op.create_table(
        "actions",
        sa.Column("action_id", sa.Integer(), nullable=False),
        sa.Column("decision_id", sa.Integer(), nullable=False),
        sa.Column("action_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("command_nonce", sa.String(length=64), nullable=True),
        sa.Column("command_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("signature", sa.LargeBinary(), nullable=True),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'executed', 'failed', 'released')", name="ck_actions_status"
        ),
        sa.ForeignKeyConstraint(
            ["decision_id"], ["policy_decisions.decision_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("action_id"),
        sa.UniqueConstraint("command_nonce"),
    )
    op.create_index("ix_actions_decision_id", "actions", ["decision_id"], unique=False)
    op.create_index(
        "ix_actions_status_executed", "actions", ["status", "executed_at"], unique=False
    )
    op.create_table(
        "decision_reviews",
        sa.Column("review_id", sa.Integer(), nullable=False),
        sa.Column("decision_id", sa.Integer(), nullable=False),
        sa.Column("reviewed_by", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "reviewed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("outcome IN ('approved', 'denied')", name="ck_reviews_outcome"),
        sa.ForeignKeyConstraint(
            ["decision_id"], ["policy_decisions.decision_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.user_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("review_id"),
    )
    op.create_index(
        "ix_decision_reviews_decision_id", "decision_reviews", ["decision_id"], unique=False
    )
    op.create_index(
        "ix_decision_reviews_reviewed_by", "decision_reviews", ["reviewed_by"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_decision_reviews_reviewed_by", table_name="decision_reviews")
    op.drop_index("ix_decision_reviews_decision_id", table_name="decision_reviews")
    op.drop_table("decision_reviews")
    op.drop_index("ix_actions_status_executed", table_name="actions")
    op.drop_index("ix_actions_decision_id", table_name="actions")
    op.drop_table("actions")
    op.drop_index("ix_policy_decisions_type_evaluated", table_name="policy_decisions")
    op.drop_index("ix_policy_decisions_target_host_id", table_name="policy_decisions")
    op.drop_index("ix_policy_decisions_alert_id", table_name="policy_decisions")
    op.drop_table("policy_decisions")
    op.drop_table("alert_features")
    op.drop_index("ix_alert_status_history_alert_changed", table_name="alert_status_history")
    op.drop_table("alert_status_history")
    op.drop_index("ix_audit_events_user_id", table_name="audit_events")
    op.drop_index("ix_audit_events_occurred_at", table_name="audit_events")
    op.drop_index("ix_audit_events_entity", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_index("ix_alerts_sensor_id", table_name="alerts")
    op.drop_index("ix_alerts_observed_at", table_name="alerts")
    op.drop_index("ix_alerts_host_id", table_name="alerts")
    op.drop_table("alerts")
    op.drop_table("users")
    op.drop_table("sensors")
    op.drop_table("hosts")
