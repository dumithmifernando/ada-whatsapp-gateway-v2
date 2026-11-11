"""Add persistent inbound ADA message deduplication.

Revision ID: 0007_inbound_message_dedupe
Revises: 0006_gateway_secrets
Create Date: 2026-10-21
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0007_inbound_message_dedupe"
down_revision: Union[str, Sequence[str], None] = "0006_gateway_secrets"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


INDEX_NAME = "uq_inbound_message_logs_ada_id"


def _remove_duplicate_inbound_ids(connection) -> None:
    duplicate_ids = connection.execute(
        sa.text(
            """
            SELECT ada_message_id
            FROM message_logs
            WHERE direction = 'inbound' AND ada_message_id IS NOT NULL
            GROUP BY ada_message_id
            HAVING COUNT(*) > 1
            """
        )
    ).scalars()
    for message_id in duplicate_ids:
        row_ids = [
            row[0]
            for row in connection.execute(
                sa.text(
                    """
                    SELECT id
                    FROM message_logs
                    WHERE direction = 'inbound' AND ada_message_id = :message_id
                    ORDER BY id
                    """
                ),
                {"message_id": message_id},
            )
        ]
        for row_id in row_ids[1:]:
            connection.execute(
                sa.text("DELETE FROM message_logs WHERE id = :row_id"),
                {"row_id": row_id},
            )


def upgrade() -> None:
    connection = op.get_bind()
    _remove_duplicate_inbound_ids(connection)
    op.drop_index("ix_message_logs_ada_message_id", table_name="message_logs")
    op.create_index(
        INDEX_NAME,
        "message_logs",
        ["ada_message_id"],
        unique=True,
        sqlite_where=sa.text("direction = 'inbound' AND ada_message_id IS NOT NULL"),
        postgresql_where=sa.text("direction = 'inbound' AND ada_message_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(INDEX_NAME, table_name="message_logs")
    op.create_index(
        "ix_message_logs_ada_message_id",
        "message_logs",
        ["ada_message_id"],
        unique=False,
    )
