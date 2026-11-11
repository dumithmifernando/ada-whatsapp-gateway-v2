"""Add tenant usage events.

Revision ID: 0010_usage_events
Revises: 0009_webhook_registrations
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0010_usage_events"
down_revision: Union[str, Sequence[str], None] = "0009_webhook_registrations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "usage_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_type", sa.String(length=16), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("reseller_id", sa.Integer(), nullable=True),
        sa.Column("channel_type", sa.String(length=16), nullable=False),
        sa.Column("units", sa.Integer(), nullable=False),
        sa.Column("unit_type", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("tenant_type", "tenant_id", "reseller_id", "channel_type", "unit_type", "created_at"):
        op.create_index(f"ix_usage_events_{column}", "usage_events", [column], unique=False)


def downgrade() -> None:
    for column in ("created_at", "unit_type", "channel_type", "reseller_id", "tenant_id", "tenant_type"):
        op.drop_index(f"ix_usage_events_{column}", table_name="usage_events")
    op.drop_table("usage_events")
