"""Add downstream webhook registrations.

Revision ID: 0009_webhook_registrations
Revises: 0008_tenant_scopes
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0009_webhook_registrations"
down_revision: Union[str, Sequence[str], None] = "0008_tenant_scopes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "webhook_registrations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("project_code", sa.String(length=64), nullable=False),
        sa.Column("callback_url", sa.String(length=500), nullable=False),
        sa.Column("events_json", sa.Text(), nullable=False),
        sa.Column("secret", sa.String(length=255), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_webhook_registrations_project_code", "webhook_registrations", ["project_code"])
    op.create_index("ix_webhook_registrations_enabled", "webhook_registrations", ["enabled"])
    op.create_index("ix_webhook_registrations_created_at", "webhook_registrations", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_webhook_registrations_created_at", table_name="webhook_registrations")
    op.drop_index("ix_webhook_registrations_enabled", table_name="webhook_registrations")
    op.drop_index("ix_webhook_registrations_project_code", table_name="webhook_registrations")
    op.drop_table("webhook_registrations")
