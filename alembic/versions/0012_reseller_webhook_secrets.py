"""Add per-reseller webhook signing secrets.

Revision ID: 0012_reseller_webhook_secrets
Revises: 0011_voice_jobs
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0012_reseller_webhook_secrets"
down_revision: Union[str, Sequence[str], None] = "0011_voice_jobs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("resellers", sa.Column("webhook_secret", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("resellers", "webhook_secret")
