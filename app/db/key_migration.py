from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.key_hashing import hash_api_key
from app.models.entities import Project


async def migrate_legacy_api_keys(database_url: str | None = None):
    url = database_url or settings.database_url
    engine = create_async_engine(url, future=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        result = await session.execute(
            select(Project).where(
                Project.api_key.is_not(None),
                Project.api_key_hash.is_(None),
            )
        )
        projects = result.scalars().all()
        for project in projects:
            project.api_key_hash = hash_api_key(project.api_key)
            if project.gateway_secret is None:
                project.gateway_secret = project.api_key
            project.api_key = None
        if projects:
            await session.commit()
    await engine.dispose()