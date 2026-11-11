from unittest.mock import AsyncMock

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api import admin_ada, messages
from app.core.key_hashing import hash_api_key
from app.db.init_db import migrate_database
from app.db.session import get_db
from app.main import app
from app.models.entities import Project, ProjectNumberBinding, WhatsAppNumber
from app.services import router_service
from app.services import text_api
from app.services import voice_api


@pytest_asyncio.fixture
async def db_session(tmp_path):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    await migrate_database(database_url)
    engine = create_async_engine(database_url, future=True)

    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session

    await engine.dispose()


@pytest_asyncio.fixture
async def api_client(db_session):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def single_project(db_session):
    project = Project(
        code="billing-test",
        name="Billing Test App",
        base_url="http://billing.test",
        api_key_hash=hash_api_key("billing-secret"),
        gateway_secret="billing-secret",
        enabled=True,
    )
    number = WhatsAppNumber(
        business_number="94710000001",
        display_name="Test Number",
        enabled=True,
    )
    binding = ProjectNumberBinding(
        project=project,
        whatsapp_number=number,
        menu_label="Billing",
        route_keywords_json='["bill", "billing"]',
        enabled=True,
    )
    db_session.add(binding)
    await db_session.commit()
    await db_session.refresh(project)
    return project


@pytest_asyncio.fixture
async def ada_mock(monkeypatch):
    client = type("ADAMock", (), {})()
    client.send_list = AsyncMock(return_value=({"data": ["menu-message-id"]}, {}))
    client.send_text = AsyncMock(return_value=({"data": ["text-message-id"]}, {}))
    client.send_template = AsyncMock(return_value=({"data": ["template-message-id"]}, {}))
    client.send_button = AsyncMock(return_value=({"data": ["button-message-id"]}, {}))
    client.send_media = AsyncMock(return_value=({"data": ["media-message-id"]}, {}))
    client.send_multiple = AsyncMock(return_value=({"data": ["multiple-message-id"]}, {}))
    client.get_status = AsyncMock(return_value={"status": "delivered"})
    client.get_waba_ids = AsyncMock(return_value={"data": []})
    monkeypatch.setattr(router_service, "ada_client", client)
    monkeypatch.setattr(messages, "ada_client", client)
    monkeypatch.setattr(text_api, "ada_client", client)
    monkeypatch.setattr(voice_api, "ada_client", client)
    monkeypatch.setattr(admin_ada, "ada_client", client)
    return client