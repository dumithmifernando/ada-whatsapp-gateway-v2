"""Add provider fields and call session permissions.

Revision ID: 0013_provider_fields_and_call_sessions
Revises: 0012_reseller_webhook_secrets
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0013_provider_fields_and_call_sessions"
down_revision: Union[str, Sequence[str], None] = "0012_reseller_webhook_secrets"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("whatsapp_numbers", sa.Column("provider", sa.String(20), nullable=False, server_default="ada"))
    op.add_column("whatsapp_numbers", sa.Column("phone_number_id", sa.String(64), nullable=True))
    op.add_column("whatsapp_numbers", sa.Column("waba_id", sa.String(64), nullable=True))
    op.add_column("whatsapp_numbers", sa.Column("provider_key_enc", sa.Text(), nullable=True))
    op.add_column("whatsapp_numbers", sa.Column("webhook_secret_enc", sa.Text(), nullable=True))
    op.create_table(
        "call_sessions",
        sa.Column("call_id", sa.String(128), nullable=False),
        sa.Column("number_id", sa.Integer(), nullable=False),
        sa.Column("project_code", sa.String(64), nullable=True),
        sa.Column("direction", sa.String(20), nullable=True),
        sa.Column("peer_wa_id", sa.String(32), nullable=True),
        sa.Column("peer_user_id", sa.String(64), nullable=True),
        sa.Column("status", sa.String(20), nullable=True),
        sa.Column("duration", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.Integer(), nullable=True),
        sa.Column("callback_data", sa.String(512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["number_id"], ["whatsapp_numbers.id"]),
        sa.PrimaryKeyConstraint("call_id"),
    )
    op.create_table(
        "call_permissions",
        sa.Column("number_id", sa.Integer(), nullable=False),
        sa.Column("peer", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["number_id"], ["whatsapp_numbers.id"]),
        sa.PrimaryKeyConstraint("number_id", "peer"),
    )


def downgrade() -> None:
    op.drop_table("call_permissions")
    op.drop_table("call_sessions")
    for column in ("webhook_secret_enc", "provider_key_enc", "waba_id", "phone_number_id", "provider"):
        op.drop_column("whatsapp_numbers", column)
