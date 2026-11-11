"""Add hashed project API keys.

Revision ID: 0005_project_api_key_hashes
Revises: 0004_registry_and_log_links
Create Date: 2026-10-08
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0005_project_api_key_hashes"
down_revision: Union[str, Sequence[str], None] = "0004_registry_and_log_links"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("api_key_hash", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("projects", "api_key_hash")