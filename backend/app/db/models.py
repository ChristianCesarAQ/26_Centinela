"""Modelo relacional de Centinela-IA.

Las restricciones de integridad se declaran también en la base de datos, de modo que
se cumplen aunque los datos no se escriban a través de la API. Las claves foráneas usan
``RESTRICT`` para impedir que se elimine la evidencia de un incidente; la excepción son
las marcas de lectura, que carecen de valor probatorio.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index,
    Integer, LargeBinary, String, Text, UniqueConstraint, Uuid, false, func, true,
)
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base

TZ = DateTime(timezone=True)
NOW = func.now()


class User(Base):
    __tablename__ = "users"
    user_id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    # NULL en las cuentas que solo acceden mediante un proveedor externo.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=NOW)
    failed_login_count: Mapped[int] = mapped_column(
        Integer, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(TZ)
    last_login_at: Mapped[datetime | None] = mapped_column(TZ)
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'analyst')", name="ck_users_role"),
    )


class Sensor(Base):
    __tablename__ = "sensors"
    sensor_id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    interface: Mapped[str | None] = mapped_column(String(64))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=NOW)


class Host(Base):
    __tablename__ = "hosts"
    host_id: Mapped[int] = mapped_column(primary_key=True)
    ip_address: Mapped[str] = mapped_column(INET, unique=True)
    hostname: Mapped[str | None] = mapped_column(String(255), unique=True)
    is_protected: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Distingue los hosts del inventario de las IP observadas en alguna alerta. Solo
    # db/seed.py lo activa, y es condición necesaria para poder aislar un host.
    is_registered: Mapped[bool] = mapped_column(
        Boolean, server_default=false())
    first_seen: Mapped[datetime] = mapped_column(TZ)
    last_seen: Mapped[datetime] = mapped_column(TZ)


class Alert(Base):
    __tablename__ = "alerts"
    alert_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    sensor_id: Mapped[int] = mapped_column(
        ForeignKey("sensors.sensor_id", ondelete="RESTRICT"))
    host_id: Mapped[int] = mapped_column(
        ForeignKey("hosts.host_id", ondelete="RESTRICT"))
    source_ip: Mapped[str | None] = mapped_column(INET)
    observed_at: Mapped[datetime] = mapped_column(TZ)
    window_start: Mapped[datetime] = mapped_column(TZ)
    window_end: Mapped[datetime] = mapped_column(TZ)
    anomaly_score: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(24), server_default="received")
    received_at: Mapped[datetime] = mapped_column(TZ, server_default=NOW)
    __table_args__ = (
        CheckConstraint(
            "anomaly_score >= 0 AND anomaly_score <= 1", name="ck_alerts_score"),
        CheckConstraint("window_end > window_start", name="ck_alerts_window"),
        CheckConstraint("observed_at >= window_start AND observed_at <= window_end",
                        name="ck_alerts_observed_in_window"),
        CheckConstraint(
            "status IN ('received', 'pending_approval', 'approved', 'rejected', "
            "'contained', 'reverted', 'logged')",
            name="ck_alerts_status"),
        UniqueConstraint(
            "sensor_id",
            "source_ip",
            "host_id",
            "window_start",
            "window_end",
            name="uq_alerts_source_target_window",
        ),
        Index("ix_alerts_host_id", "host_id"),
        Index("ix_alerts_source_ip", "source_ip"),
        Index("ix_alerts_sensor_id", "sensor_id"),
        Index("ix_alerts_observed_at", "observed_at"),
    )


class AlertStatusHistory(Base):
    """Historial de estados de una alerta; la aplicación solo añade filas."""

    __tablename__ = "alert_status_history"
    history_id: Mapped[int] = mapped_column(primary_key=True)
    alert_id: Mapped[UUID] = mapped_column(
        ForeignKey("alerts.alert_id", ondelete="RESTRICT"))
    old_status: Mapped[str | None] = mapped_column(String(24))
    new_status: Mapped[str] = mapped_column(String(24))
    changed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"))
    reason: Mapped[str | None] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(TZ, server_default=NOW)
    __table_args__ = (
        Index("ix_alert_status_history_alert_changed", "alert_id", "changed_at"),
    )


class AlertRead(Base):
    """Marca de lectura individual: cada usuario conserva sus alertas pendientes."""

    __tablename__ = "alert_reads"
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    alert_id: Mapped[UUID] = mapped_column(
        ForeignKey("alerts.alert_id", ondelete="CASCADE"), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(TZ, server_default=NOW)
    __table_args__ = (Index("ix_alert_reads_alert_id", "alert_id"),)


class AlertFeatures(Base):
    __tablename__ = "alert_features"
    alert_id: Mapped[UUID] = mapped_column(
        ForeignKey("alerts.alert_id", ondelete="RESTRICT"), primary_key=True)
    dst_ports_distinct: Mapped[int] = mapped_column(Integer)
    dst_ips_distinct: Mapped[int] = mapped_column(Integer)
    syn_count: Mapped[int] = mapped_column(Integer)
    syn_ack_ratio: Mapped[float] = mapped_column(Float)
    pkt_count: Mapped[int] = mapped_column(Integer)
    mean_pkt_size: Mapped[float] = mapped_column(Float)
    __table_args__ = (
        CheckConstraint(
            "dst_ports_distinct >= 0 AND dst_ips_distinct >= 0 AND syn_count >= 0 "
            "AND syn_ack_ratio >= 0 AND pkt_count >= 0 AND mean_pkt_size >= 0",
            name="ck_alert_features_non_negative"),
    )


class AgentAnalysis(Base):
    """Resultado íntegro de un análisis, incluidos los que no alcanzaron una decisión."""

    __tablename__ = "agent_analyses"
    analysis_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    alert_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("alerts.alert_id", ondelete="RESTRICT"))
    decision_id: Mapped[int | None] = mapped_column(
        ForeignKey("policy_decisions.decision_id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    started_at: Mapped[datetime] = mapped_column(TZ, nullable=False)
    finished_at: Mapped[datetime] = mapped_column(TZ, nullable=False)
    rag_available: Mapped[bool] = mapped_column(Boolean, nullable=False)
    context_doc_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    action: Mapped[str | None] = mapped_column(String(64))
    confidence: Mapped[float | None] = mapped_column(Float)
    model_confidence: Mapped[float | None] = mapped_column(Float)
    proposed_ttl_min: Mapped[int | None] = mapped_column(Integer)
    rationale: Mapped[str | None] = mapped_column(Text)
    precedent_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    target_host_id: Mapped[int | None] = mapped_column(
        ForeignKey("hosts.host_id", ondelete="RESTRICT"))
    evaluated_at: Mapped[datetime | None] = mapped_column(TZ)
    autonomous_actions_in_window: Mapped[int | None] = mapped_column(Integer)
    decision_type: Mapped[str | None] = mapped_column(String(24))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    decision_ttl_min: Mapped[int | None] = mapped_column(Integer)
    errors: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    __table_args__ = (
        CheckConstraint(
            "status IN ('completed', 'failed', 'invalid_input')",
            name="ck_agent_analyses_status"),
        Index("ix_agent_analyses_alert_id", "alert_id"),
        Index("ix_agent_analyses_decision_id", "decision_id"),
    )


class PolicyDecision(Base):
    """Propuesta del agente junto con la resolución del motor de políticas.

    La acción, la confianza y el TTL no tienen restricciones CHECK de forma deliberada:
    una propuesta inválida se rechaza, y ese rechazo también debe quedar registrado.
    ``target_host_id`` es NULL cuando el host no figura en el inventario.
    """
    __tablename__ = "policy_decisions"
    decision_id: Mapped[int] = mapped_column(primary_key=True)
    alert_id: Mapped[UUID] = mapped_column(
        ForeignKey("alerts.alert_id", ondelete="RESTRICT"))
    target_host_id: Mapped[int | None] = mapped_column(
        ForeignKey("hosts.host_id", ondelete="RESTRICT"))
    proposed_action: Mapped[str] = mapped_column(String(64))
    confidence: Mapped[float | None] = mapped_column(Float)
    reversible: Mapped[bool] = mapped_column(Boolean)
    ttl_min: Mapped[int | None] = mapped_column(Integer)
    decision_type: Mapped[str] = mapped_column(String(24))
    reason: Mapped[str] = mapped_column(Text)
    evaluated_at: Mapped[datetime] = mapped_column(TZ, server_default=NOW)
    autonomous_actions_in_window: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        CheckConstraint(
            "decision_type IN ('autonomous', 'approval_required', 'log_only', 'rejected')",
            name="ck_decisions_type"),
        CheckConstraint("autonomous_actions_in_window >= 0",
                        name="ck_decisions_count"),
        Index("ix_policy_decisions_alert_id", "alert_id"),
        Index("ix_policy_decisions_target_host_id", "target_host_id"),
        Index("ix_policy_decisions_type_evaluated",
              "decision_type", "evaluated_at"),
    )


class DecisionReview(Base):
    __tablename__ = "decision_reviews"
    review_id: Mapped[int] = mapped_column(primary_key=True)
    decision_id: Mapped[int] = mapped_column(
        ForeignKey("policy_decisions.decision_id", ondelete="RESTRICT"))
    reviewed_by: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"))
    outcome: Mapped[str] = mapped_column(String(16))
    comment: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime] = mapped_column(TZ, server_default=NOW)
    __table_args__ = (
        CheckConstraint("outcome IN ('approved', 'denied')",
                        name="ck_reviews_outcome"),
        Index("ix_decision_reviews_decision_id", "decision_id"),
        Index("ix_decision_reviews_reviewed_by", "reviewed_by"),
    )


class Action(Base):
    """Contención derivada de una decisión, con el comando firmado que la autoriza.

    La unicidad de ``command_nonce`` impide asociar un mismo comando a dos acciones.
    ``expires_at`` es NULL si no hay una liberación automática pendiente.
    """
    __tablename__ = "actions"
    action_id: Mapped[int] = mapped_column(primary_key=True)
    decision_id: Mapped[int] = mapped_column(
        ForeignKey("policy_decisions.decision_id", ondelete="RESTRICT"))
    action_type: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), server_default="pending")
    command_nonce: Mapped[str | None] = mapped_column(String(64), unique=True)
    command_timestamp: Mapped[datetime | None] = mapped_column(TZ)
    signature: Mapped[bytes | None] = mapped_column(LargeBinary)
    requested_at: Mapped[datetime] = mapped_column(TZ, server_default=NOW)
    executed_at: Mapped[datetime | None] = mapped_column(TZ)
    expires_at: Mapped[datetime | None] = mapped_column(TZ)
    released_at: Mapped[datetime | None] = mapped_column(TZ)
    result: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'executed', 'failed', 'released')",
                        name="ck_actions_status"),
        Index("ix_actions_decision_id", "decision_id"),
        Index("ix_actions_status_executed", "status", "executed_at"),
        Index("ix_actions_status_expires", "status", "expires_at"),
    )


class AuditEvent(Base):
    """Registro de auditoría de las operaciones relevantes para la seguridad.

    Las columnas ``details_*`` están reservadas: ningún componente las escribe.
    """

    __tablename__ = "audit_events"
    audit_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"))
    event_type: Mapped[str] = mapped_column(String(64))
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str] = mapped_column(String(64))
    details_ciphertext: Mapped[bytes | None] = mapped_column(
        LargeBinary)
    details_nonce: Mapped[bytes | None] = mapped_column(LargeBinary)
    occurred_at: Mapped[datetime] = mapped_column(TZ, server_default=NOW)
    __table_args__ = (
        Index("ix_audit_events_entity", "entity_type", "entity_id"),
        Index("ix_audit_events_occurred_at", "occurred_at"),
        Index("ix_audit_events_user_id", "user_id"),
    )


class ExternalIdentity(Base):
    """Cuenta de un proveedor externo vinculada a un usuario local.

    La identidad es el par (``provider``, ``subject``). El correo es informativo: puede
    cambiar o reasignarse y no sirve para acreditar a una persona.
    """
    __tablename__ = "external_identities"
    identity_id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"))
    provider: Mapped[str] = mapped_column(String(32))
    subject: Mapped[str] = mapped_column(String(255))
    email: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=NOW)
    last_login_at: Mapped[datetime | None] = mapped_column(TZ)
    __table_args__ = (
        UniqueConstraint("provider", "subject",
                         name="uq_external_identity_subject"),
        UniqueConstraint("user_id", "provider",
                         name="uq_external_identity_user_provider"),
    )


class AuthSession(Base):
    """Sesión de navegador.

    Solo se almacena el hash del token, de modo que una lectura de la tabla no permite
    suplantar sesiones activas.
    """
    __tablename__ = "auth_sessions"
    session_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"))
    auth_method: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=NOW)
    expires_at: Mapped[datetime] = mapped_column(TZ)
    last_seen_at: Mapped[datetime] = mapped_column(TZ, server_default=NOW)
    revoked_at: Mapped[datetime | None] = mapped_column(TZ)
    __table_args__ = (
        CheckConstraint("auth_method IN ('password', 'google')",
                        name="ck_auth_sessions_method"),
        Index("ix_auth_sessions_user_id", "user_id"),
        Index("ix_auth_sessions_expires_at", "expires_at"),
    )


class OAuthLoginAttempt(Base):
    """Datos efímeros de un inicio de sesión OAuth, eliminados al primer uso."""
    __tablename__ = "oauth_login_attempts"
    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    nonce: Mapped[str] = mapped_column(String(64))
    code_verifier: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=NOW)
    expires_at: Mapped[datetime] = mapped_column(TZ)
    __table_args__ = (
        Index("ix_oauth_login_attempts_expires_at", "expires_at"),
    )
