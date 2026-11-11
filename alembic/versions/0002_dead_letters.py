"""Add dead-letter records for failed project forwarding.

Revision ID: 0002_dead_letters
Revises: 0001_initial
Create Date: 2026-10-08
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0002_dead_letters"
down_revision: Union[str, Sequence[str], None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dead_letters",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("project_code", sa.String(length=64), nullable=True),
        sa.Column("target_url", sa.String(length=500), nullable=False),
        sa.Column("business_number", sa.String(length=64), nullable=True),
        sa.Column("customer_number", sa.String(length=64), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text(), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_dead_letters_project_code", "dead_letters", ["project_code"], unique=False)
    op.create_index("ix_dead_letters_business_number", "dead_letters", ["business_number"], unique=False)
    op.create_index("ix_dead_letters_customer_number", "dead_letters", ["customer_number"], unique=False)
    op.create_index("ix_dead_letters_status", "dead_letters", ["status"], unique=False)
    op.create_index("ix_dead_letters_created_at", "dead_letters", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_table("dead_letters")