"""Add project archiving and dead-letter message correlation.

Revision ID: 0004_registry_and_log_links
Revises: 0003_status_events
Create Date: 2026-10-08
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0004_registry_and_log_links"
down_revision: Union[str, Sequence[str], None] = "0003_status_events"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("archived_at", sa.DateTime(), nullable=True))
    op.create_index("ix_projects_archived_at", "projects", ["archived_at"], unique=False)
    op.add_column("dead_letters", sa.Column("ada_message_id", sa.String(length=128), nullable=True))
    op.create_index("ix_dead_letters_ada_message_id", "dead_letters", ["ada_message_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_dead_letters_ada_message_id", table_name="dead_letters")
    op.drop_column("dead_letters", "ada_message_id")
    op.drop_index("ix_projects_archived_at", table_name="projects")
    op.drop_column("projects", "archived_at")