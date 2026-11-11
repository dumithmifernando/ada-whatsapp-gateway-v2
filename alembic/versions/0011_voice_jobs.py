"""Add asynchronous voice jobs.

Revision ID: 0011_voice_jobs
Revises: 0010_usage_events
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0011_voice_jobs"
down_revision: Union[str, Sequence[str], None] = "0010_usage_events"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "voice_jobs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("operation", sa.String(length=16), nullable=False),
        sa.Column("result_json", sa.Text(), nullable=False),
        sa.Column("callback_url", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("project_id", "status", "created_at"):
        op.create_index(f"ix_voice_jobs_{column}", "voice_jobs", [column], unique=False)


def downgrade() -> None:
    for column in ("created_at", "status", "project_id"):
        op.drop_index(f"ix_voice_jobs_{column}", table_name="voice_jobs")
    op.drop_table("voice_jobs")
