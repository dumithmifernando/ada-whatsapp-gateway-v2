"""Add tenant categories, reseller ownership, channel types, and API scopes.

Revision ID: 0008_tenant_scopes
Revises: 0007_inbound_message_dedupe
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0008_tenant_scopes"
down_revision: Union[str, Sequence[str], None] = "0007_inbound_message_dedupe"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "resellers",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("plan", sa.String(length=64), nullable=False, server_default="standard"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("monthly_quota", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_resellers_status", "resellers", ["status"], unique=False)

    op.create_table(
        "reseller_customers",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("reseller_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.ForeignKeyConstraint(["reseller_id"], ["resellers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_reseller_customers_reseller_id", "reseller_customers", ["reseller_id"], unique=False)
    op.create_index("ix_reseller_customers_status", "reseller_customers", ["status"], unique=False)

    op.add_column(
        "projects",
        sa.Column("tenant_type", sa.String(length=16), nullable=False, server_default="internal"),
    )
    op.add_column(
        "projects",
        sa.Column(
            "api_key_scopes_json",
            sa.Text(),
            nullable=False,
            server_default='["internal:text", "internal:voice"]',
        ),
    )
    op.add_column(
        "projects",
        sa.Column("api_key_reseller_id", sa.Integer(), nullable=True),
    )
    with op.batch_alter_table("projects", recreate="always") as batch:
        batch.create_foreign_key(
            "fk_projects_api_key_reseller",
            "resellers",
            ["api_key_reseller_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_index("ix_projects_tenant_type", "projects", ["tenant_type"], unique=False)
    op.create_index("ix_projects_api_key_reseller_id", "projects", ["api_key_reseller_id"], unique=False)

    op.add_column(
        "project_number_bindings",
        sa.Column("reseller_customer_id", sa.Integer(), nullable=True),
    )
    with op.batch_alter_table("project_number_bindings", recreate="always") as batch:
        batch.alter_column("project_id", nullable=True)
        batch.create_check_constraint(
            "ck_binding_tenant_owner",
            "(project_id IS NOT NULL AND reseller_customer_id IS NULL) OR "
            "(project_id IS NULL AND reseller_customer_id IS NOT NULL)",
        )
        batch.create_foreign_key(
            "fk_bindings_reseller_customer",
            "reseller_customers",
            ["reseller_customer_id"],
            ["id"],
            ondelete="CASCADE",
        )
    op.create_index(
        "ix_project_number_bindings_reseller_customer_id",
        "project_number_bindings",
        ["reseller_customer_id"],
        unique=False,
    )

    op.add_column(
        "message_logs",
        sa.Column("channel_type", sa.String(length=16), nullable=False, server_default="text"),
    )
    op.create_index("ix_message_logs_channel_type", "message_logs", ["channel_type"], unique=False)

    connection = op.get_bind()
    connection.execute(
        sa.text(
            "UPDATE projects SET tenant_type = 'internal' "
            "WHERE tenant_type IS NULL OR tenant_type = ''"
        )
    )
    connection.execute(
        sa.text(
            "UPDATE projects SET api_key_scopes_json = "
            " '[\"internal:text\", \"internal:voice\"]' "
            "WHERE api_key_scopes_json IS NULL OR api_key_scopes_json = ''"
        )
    )


def downgrade() -> None:
    connection = op.get_bind()
    message_indexes = {
        index["name"] for index in sa.inspect(connection).get_indexes("message_logs")
    }
    if "ix_message_logs_channel_type" in message_indexes:
        op.drop_index("ix_message_logs_channel_type", table_name="message_logs")
    message_columns = {
        column["name"] for column in sa.inspect(connection).get_columns("message_logs")
    }
    if "channel_type" in message_columns:
        op.drop_column("message_logs", "channel_type")

    op.drop_index(
        "ix_project_number_bindings_reseller_customer_id",
        table_name="project_number_bindings",
    )
    binding_constraints = {
        constraint.get("name")
        for constraint in sa.inspect(op.get_bind()).get_check_constraints(
            "project_number_bindings"
        )
    }
    with op.batch_alter_table("project_number_bindings", recreate="always") as batch:
        batch.drop_constraint("fk_bindings_reseller_customer", type_="foreignkey")
        if "ck_binding_tenant_owner" in binding_constraints:
            batch.drop_constraint("ck_binding_tenant_owner", type_="check")
        batch.drop_column("reseller_customer_id")
        batch.alter_column("project_id", nullable=False)

    op.drop_index("ix_projects_api_key_reseller_id", table_name="projects")
    op.drop_index("ix_projects_tenant_type", table_name="projects")
    with op.batch_alter_table("projects", recreate="always") as batch:
        batch.drop_constraint("fk_projects_api_key_reseller", type_="foreignkey")
        batch.drop_column("api_key_reseller_id")
        batch.drop_column("api_key_scopes_json")
        batch.drop_column("tenant_type")

    op.drop_index("ix_reseller_customers_status", table_name="reseller_customers")
    op.drop_index("ix_reseller_customers_reseller_id", table_name="reseller_customers")
    op.drop_table("reseller_customers")
    op.drop_index("ix_resellers_status", table_name="resellers")
    op.drop_table("resellers")
