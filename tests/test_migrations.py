from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.init_db import migrate_database


async def test_initial_migration_creates_gateway_schema(tmp_path):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'migration-test.db'}"

    await migrate_database(database_url)

    engine = create_async_engine(database_url, future=True)
    async with engine.connect() as connection:
        tables = await connection.run_sync(
            lambda sync_connection: set(inspect(sync_connection).get_table_names())
        )
        project_columns = await connection.run_sync(
            lambda sync_connection: {
                column["name"] for column in inspect(sync_connection).get_columns("projects")
            }
        )
        log_columns = await connection.run_sync(
            lambda sync_connection: {
                column["name"] for column in inspect(sync_connection).get_columns("message_logs")
            }
        )
    await engine.dispose()

    assert {
        "alembic_version",
        "projects",
        "whatsapp_numbers",
        "project_number_bindings",
        "conversation_sessions",
        "message_logs",
        "dead_letters",
        "status_events",
        "resellers",
        "reseller_customers",
        "usage_events",
    } <= tables
    assert "api_key_hash" in project_columns
    assert "gateway_secret" in project_columns
    assert {
        "tenant_type",
        "api_key_scopes_json",
        "api_key_reseller_id",
    } <= project_columns
    assert "channel_type" in log_columns