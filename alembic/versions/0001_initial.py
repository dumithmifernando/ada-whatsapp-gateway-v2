"""Create the initial gateway schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-10-08
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0001_initial"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=False),
        sa.Column("incoming_path", sa.String(length=255), nullable=False),
        sa.Column("api_key", sa.String(length=255), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_projects_code", "projects", ["code"], unique=True)
    op.create_index("ix_projects_enabled", "projects", ["enabled"], unique=False)

    op.create_table(
        "whatsapp_numbers",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("business_number", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_whatsapp_numbers_business_number",
        "whatsapp_numbers",
        ["business_number"],
        unique=True,
    )
    op.create_index("ix_whatsapp_numbers_enabled", "whatsapp_numbers", ["enabled"], unique=False)

    op.create_table(
        "project_number_bindings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("whatsapp_number_id", sa.Integer(), nullable=False),
        sa.Column("menu_label", sa.String(length=80), nullable=False),
        sa.Column("menu_description", sa.String(length=160), nullable=True),
        sa.Column("route_keywords_json", sa.Text(), nullable=False),
        sa.Column("menu_order", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["whatsapp_number_id"], ["whatsapp_numbers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "whatsapp_number_id", name="uq_project_number"),
    )
    op.create_index("ix_project_number_bindings_project_id", "project_number_bindings", ["project_id"], unique=False)
    op.create_index("ix_project_number_bindings_whatsapp_number_id", "project_number_bindings", ["whatsapp_number_id"], unique=False)
    op.create_index("ix_project_number_bindings_enabled", "project_number_bindings", ["enabled"], unique=False)

    op.create_table(
        "conversation_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("business_number", sa.String(length=64), nullable=False),
        sa.Column("customer_number", sa.String(length=64), nullable=False),
        sa.Column("active_project_code", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("context_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_activity_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_conversation_sessions_business_number", "conversation_sessions", ["business_number"], unique=False)
    op.create_index("ix_conversation_sessions_customer_number", "conversation_sessions", ["customer_number"], unique=False)
    op.create_index("ix_conversation_sessions_active_project_code", "conversation_sessions", ["active_project_code"], unique=False)
    op.create_index("ix_conversation_sessions_status", "conversation_sessions", ["status"], unique=False)
    op.create_index("ix_conversation_sessions_expires_at", "conversation_sessions", ["expires_at"], unique=False)
    op.create_index(
        "ix_session_lookup",
        "conversation_sessions",
        ["business_number", "customer_number", "status"],
        unique=False,
    )

    op.create_table(
        "message_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("direction", sa.String(length=16), nullable=False),
        sa.Column("project_code", sa.String(length=64), nullable=True),
        sa.Column("business_number", sa.String(length=64), nullable=True),
        sa.Column("customer_number", sa.String(length=64), nullable=True),
        sa.Column("message_type", sa.String(length=32), nullable=True),
        sa.Column("ada_message_id", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=True),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_message_logs_direction", "message_logs", ["direction"], unique=False)
    op.create_index("ix_message_logs_project_code", "message_logs", ["project_code"], unique=False)
    op.create_index("ix_message_logs_business_number", "message_logs", ["business_number"], unique=False)
    op.create_index("ix_message_logs_customer_number", "message_logs", ["customer_number"], unique=False)
    op.create_index("ix_message_logs_ada_message_id", "message_logs", ["ada_message_id"], unique=False)
    op.create_index("ix_message_logs_status", "message_logs", ["status"], unique=False)
    op.create_index("ix_message_logs_created_at", "message_logs", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_table("message_logs")
    op.drop_table("conversation_sessions")
    op.drop_table("project_number_bindings")
    op.drop_table("whatsapp_numbers")
    op.drop_table("projects")