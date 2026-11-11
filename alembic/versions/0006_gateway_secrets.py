"""Separate downstream gateway secrets from hashed project API keys.

Revision ID: 0006_gateway_secrets
Revises: 0005_project_api_key_hashes
Create Date: 2026-10-08
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0006_gateway_secrets"
down_revision: Union[str, Sequence[str], None] = "0005_project_api_key_hashes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("gateway_secret", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("projects", "gateway_secret")