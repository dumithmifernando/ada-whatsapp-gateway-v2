import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core.key_hashing import verify_api_key
from app.core.security import authenticate_project
from app.db.key_migration import migrate_legacy_api_keys
from app.models.entities import Project


ADMIN_HEADERS = {"X-Admin-Key": "replace-admin-key"}


@pytest.mark.asyncio
async def test_project_authentication_accepts_project_key(db_session, single_project):
    project = await authenticate_project(db_session, "billing-test", "billing-secret")

    assert project.code == "billing-test"


@pytest.mark.asyncio
async def test_project_authentication_rejects_invalid_key(db_session, single_project):
    with pytest.raises(HTTPException) as error:
        await authenticate_project(db_session, "billing-test", "wrong-secret")

    assert error.value.status_code == 401


@pytest.mark.asyncio
async def test_project_creation_stores_only_hashed_key(api_client, db_session):
    response = await api_client.post(
        "/api/admin/projects",
        headers=ADMIN_HEADERS,
        json={
            "code": "hashed-project",
            "name": "Hashed Project",
            "base_url": "http://hashed.test",
            "api_key": "create-secret",
        },
    )

    assert response.status_code == 200
    project = (await db_session.execute(
        select(Project).where(Project.code == "hashed-project")
    )).scalar_one()
    assert project.api_key is None
    assert project.api_key_hash is not None
    assert verify_api_key("create-secret", project.api_key_hash)


@pytest.mark.asyncio
async def test_legacy_project_key_is_backfilled(db_session):
    project = Project(
        code="legacy-project",
        name="Legacy Project",
        base_url="http://legacy.test",
        api_key="legacy-secret",
    )
    db_session.add(project)
    await db_session.commit()
    database_url = str(db_session.bind.url)

    await migrate_legacy_api_keys(database_url)
    db_session.expire_all()
    migrated = (await db_session.execute(
        select(Project).where(Project.code == "legacy-project")
    )).scalar_one()

    assert migrated.api_key is None
    assert migrated.api_key_hash is not None
    assert verify_api_key("legacy-secret", migrated.api_key_hash)


@pytest.mark.asyncio
async def test_project_key_rotation_invalidates_old_key(api_client, db_session, single_project):
    rotated = await api_client.post(
        "/api/admin/projects/billing-test/rotate-key",
        headers=ADMIN_HEADERS,
    )

    assert rotated.status_code == 200
    new_key = rotated.json()["api_key"]
    with pytest.raises(HTTPException) as old_error:
        await authenticate_project(db_session, "billing-test", "billing-secret")
    assert old_error.value.status_code == 401
    assert (await authenticate_project(db_session, "billing-test", new_key)).code == "billing-test"


@pytest.mark.asyncio
async def test_project_key_with_wrong_scope_gets_forbidden(api_client, db_session, single_project):
    single_project.api_key_scopes_json = '["internal:voice"]'
    await db_session.commit()

    response = await api_client.post(
        "/api/messages/text",
        headers={
            "X-Project-Code": "billing-test",
            "X-Project-Key": "billing-secret",
        },
        json={"to_number": "94710000002", "text": "hello"},
    )

    assert response.status_code == 403