import asyncio
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine
from app.core.config import settings
from app.db.key_migration import migrate_legacy_api_keys


ALEMBIC_CONFIG_PATH = Path(__file__).resolve().parents[2] / "alembic.ini"
BASELINE_TABLES = frozenset(
    {
        "projects",
        "whatsapp_numbers",
        "project_number_bindings",
        "conversation_sessions",
        "message_logs",
    }
)

def migration_config(database_url: str | None = None) -> Config:
    config = Config(str(ALEMBIC_CONFIG_PATH))
    if database_url:
        config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return config


async def migrate_database(database_url: str | None = None):
    url = database_url or settings.database_url
    engine = create_async_engine(url, future=True)
    async with engine.connect() as connection:
        tables = await connection.run_sync(
            lambda sync_connection: set(inspect(sync_connection).get_table_names())
        )
        version_rows = []
        if "alembic_version" in tables:
            version_rows = list(
                (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalars()
            )
    await engine.dispose()

    config = migration_config(database_url)
    if not version_rows and tables.intersection(BASELINE_TABLES):
        if not BASELINE_TABLES.issubset(tables):
            missing = ", ".join(sorted(BASELINE_TABLES - tables))
            raise RuntimeError(f"Legacy database is missing baseline tables: {missing}")
        await asyncio.to_thread(command.stamp, config, "head")
        return

    await asyncio.to_thread(command.upgrade, config, "head")


async def init_db():
    await migrate_database()
    await migrate_legacy_api_keys()
