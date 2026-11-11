"""Add durable ADA delivery status events.

Revision ID: 0003_status_events
Revises: 0002_dead_letters
Create Date: 2026-10-08
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003_status_events"
down_revision: Union[str, Sequence[str], None] = "0002_dead_letters"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "status_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("event_key", sa.String(length=64), nullable=False),
        sa.Column("ada_message_id", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("matched_log_id", sa.Integer(), nullable=True),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["matched_log_id"], ["message_logs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_status_events_event_key", "status_events", ["event_key"], unique=True)
    op.create_index("ix_status_events_ada_message_id", "status_events", ["ada_message_id"], unique=False)
    op.create_index("ix_status_events_status", "status_events", ["status"], unique=False)
    op.create_index("ix_status_events_created_at", "status_events", ["created_at"], unique=False)
    op.create_index(
        "ix_status_events_message_status",
        "status_events",
        ["ada_message_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("status_events")