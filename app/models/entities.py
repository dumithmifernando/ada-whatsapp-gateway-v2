from __future__ import annotations
from datetime import datetime, timezone
from sqlalchemy import (
    String, Text, DateTime, Integer, Boolean, ForeignKey,
    UniqueConstraint, Index, CheckConstraint, text
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Reseller(Base):
    __tablename__ = "resellers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160))
    plan: Mapped[str] = mapped_column(String(64), default="standard")
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    monthly_quota: Mapped[int] = mapped_column(Integer, default=0)
    webhook_secret: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

    customers: Mapped[list["ResellerCustomer"]] = relationship(
        back_populates="reseller", cascade="all, delete-orphan"
    )
    api_key_projects: Mapped[list["Project"]] = relationship(back_populates="api_key_reseller")


class ResellerCustomer(Base):
    __tablename__ = "reseller_customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    reseller_id: Mapped[int] = mapped_column(ForeignKey("resellers.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)

    reseller: Mapped["Reseller"] = relationship(back_populates="customers")
    bindings: Mapped[list["ProjectNumberBinding"]] = relationship(
        back_populates="reseller_customer", cascade="all, delete-orphan"
    )


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    base_url: Mapped[str] = mapped_column(String(500))
    incoming_path: Mapped[str] = mapped_column(String(255), default="/api/whatsapp/incoming")
    api_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    api_key_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    api_key_scopes_json: Mapped[str] = mapped_column(
        Text, default='["internal:text", "internal:voice"]', server_default='["internal:text", "internal:voice"]'
    )
    api_key_reseller_id: Mapped[int | None] = mapped_column(
        ForeignKey("resellers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    gateway_secret: Mapped[str | None] = mapped_column(String(255), nullable=True)
    tenant_type: Mapped[str] = mapped_column(String(16), default="internal", server_default="internal", index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    bindings: Mapped[list["ProjectNumberBinding"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    api_key_reseller: Mapped["Reseller | None"] = relationship(back_populates="api_key_projects")


class WhatsAppNumber(Base):
    __tablename__ = "whatsapp_numbers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_number: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    provider: Mapped[str] = mapped_column(String(20), default="ada", server_default="ada")
    phone_number_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    waba_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    provider_key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    webhook_secret_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

    bindings: Mapped[list["ProjectNumberBinding"]] = relationship(
        back_populates="whatsapp_number", cascade="all, delete-orphan"
    )


class ProjectNumberBinding(Base):
    __tablename__ = "project_number_bindings"
    __table_args__ = (
        UniqueConstraint("project_id", "whatsapp_number_id", name="uq_project_number"),
        CheckConstraint(
            "(project_id IS NOT NULL AND reseller_customer_id IS NULL) OR "
            "(project_id IS NULL AND reseller_customer_id IS NOT NULL)",
            name="ck_binding_tenant_owner",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True
    )
    reseller_customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("reseller_customers.id", ondelete="CASCADE"), nullable=True, index=True
    )
    whatsapp_number_id: Mapped[int] = mapped_column(ForeignKey("whatsapp_numbers.id", ondelete="CASCADE"), index=True)
    menu_label: Mapped[str] = mapped_column(String(80))
    menu_description: Mapped[str | None] = mapped_column(String(160), nullable=True)
    route_keywords_json: Mapped[str] = mapped_column(Text, default="[]")
    menu_order: Mapped[int] = mapped_column(Integer, default=100)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)

    project: Mapped["Project"] = relationship(back_populates="bindings")
    reseller_customer: Mapped["ResellerCustomer | None"] = relationship(back_populates="bindings")
    whatsapp_number: Mapped["WhatsAppNumber"] = relationship(back_populates="bindings")


class ConversationSession(Base):
    __tablename__ = "conversation_sessions"
    __table_args__ = (
        Index("ix_session_lookup", "business_number", "customer_number", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_number: Mapped[str] = mapped_column(String(64), index=True)
    customer_number: Mapped[str] = mapped_column(String(64), index=True)
    active_project_code: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    context_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    last_activity_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class MessageLog(Base):
    __tablename__ = "message_logs"
    __table_args__ = (
        Index(
            "uq_inbound_message_logs_ada_id",
            "ada_message_id",
            unique=True,
            sqlite_where=text("direction = 'inbound' AND ada_message_id IS NOT NULL"),
            postgresql_where=text("direction = 'inbound' AND ada_message_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    direction: Mapped[str] = mapped_column(String(16), index=True)
    project_code: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    business_number: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    customer_number: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    message_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    channel_type: Mapped[str] = mapped_column(String(16), default="text", server_default="text", index=True)
    ada_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    payload: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class DeadLetter(Base):
    __tablename__ = "dead_letters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_code: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    target_url: Mapped[str] = mapped_column(String(500))
    business_number: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    customer_number: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    ada_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text)
    payload: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class StatusEvent(Base):
    __tablename__ = "status_events"
    __table_args__ = (
        Index("ix_status_events_message_status", "ada_message_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    ada_message_id: Mapped[str] = mapped_column(String(128), index=True)
    status: Mapped[str] = mapped_column(String(32), index=True)
    matched_log_id: Mapped[int | None] = mapped_column(
        ForeignKey("message_logs.id", ondelete="SET NULL"), nullable=True
    )
    payload: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class WebhookRegistration(Base):
    __tablename__ = "webhook_registrations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_code: Mapped[str] = mapped_column(String(64), index=True)
    callback_url: Mapped[str] = mapped_column(String(500))
    events_json: Mapped[str] = mapped_column(Text, default="[]")
    secret: Mapped[str | None] = mapped_column(String(255), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class UsageEvent(Base):
    __tablename__ = "usage_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_type: Mapped[str] = mapped_column(String(16), index=True)
    tenant_id: Mapped[int] = mapped_column(Integer, index=True)
    reseller_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    channel_type: Mapped[str] = mapped_column(String(16), index=True)
    units: Mapped[int] = mapped_column(Integer)
    unit_type: Mapped[str] = mapped_column(String(32), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class VoiceJob(Base):
    __tablename__ = "voice_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    operation: Mapped[str] = mapped_column(String(16))
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    callback_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class CallSession(Base):
    __tablename__ = "call_sessions"

    call_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    number_id: Mapped[int] = mapped_column(ForeignKey("whatsapp_numbers.id"), nullable=False)
    project_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    direction: Mapped[str | None] = mapped_column(String(20), nullable=True)
    peer_wa_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    peer_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    duration: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    callback_data: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP")
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CallPermission(Base):
    __tablename__ = "call_permissions"

    number_id: Mapped[int] = mapped_column(ForeignKey("whatsapp_numbers.id"), primary_key=True)
    peer: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
