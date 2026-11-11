import json
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.key_hashing import hash_api_key
from app.models.entities import (
    ConversationSession,
    MessageLog,
    Project,
    Reseller,
    WebhookRegistration,
)


@pytest.mark.asyncio
async def test_internal_text_router_requires_text_scope(api_client, db_session, single_project):
    single_project.api_key_scopes_json = '["internal:voice"]'
    await db_session.commit()

    response = await api_client.get(
        "/v1/internal/text/conversations",
        headers={"X-Project-Code": "billing-test", "X-Project-Key": "billing-secret"},
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_reseller_text_router_isolated_to_authenticated_reseller(api_client, db_session):
    reseller_one = Reseller(name="One", monthly_quota=100)
    reseller_two = Reseller(name="Two", monthly_quota=100)
    db_session.add_all([reseller_one, reseller_two])
    await db_session.flush()

    project_one = Project(
        code="reseller-one-project",
        name="One Project",
        base_url="http://one.test",
        tenant_type="reseller",
        api_key_hash=hash_api_key("one-secret"),
        api_key_scopes_json='["reseller:text"]',
        api_key_reseller_id=reseller_one.id,
    )
    project_two = Project(
        code="reseller-two-project",
        name="Two Project",
        base_url="http://two.test",
        tenant_type="reseller",
        api_key_hash=hash_api_key("two-secret"),
        api_key_scopes_json='["reseller:text"]',
        api_key_reseller_id=reseller_two.id,
    )
    db_session.add_all([project_one, project_two])
    await db_session.flush()
    db_session.add_all([
        MessageLog(
            direction="outbound",
            project_code=project_one.code,
            message_type="text",
            channel_type="text",
            payload=json.dumps({"text": "one"}),
            created_at=datetime.utcnow(),
        ),
        MessageLog(
            direction="outbound",
            project_code=project_two.code,
            message_type="text",
            channel_type="text",
            payload=json.dumps({"text": "two"}),
            created_at=datetime.utcnow(),
        ),
        ConversationSession(
            business_number="10001",
            customer_number="20001",
            active_project_code=project_two.code,
            status="active",
            context_json="{}",
            created_at=datetime.utcnow(),
            last_activity_at=datetime.utcnow(),
            expires_at=datetime.utcnow() + timedelta(minutes=30),
        ),
    ])
    db_session.add(
        WebhookRegistration(
            project_code=project_two.code,
            callback_url="https://two.test/callback",
            events_json="[]",
            enabled=True,
        )
    )
    await db_session.commit()

    headers = {
        "X-Project-Code": project_one.code,
        "X-Project-Key": "one-secret",
    }
    conversations = await api_client.get("/v1/reseller/text/conversations", headers=headers)
    sessions = await api_client.get("/v1/reseller/text/sessions", headers=headers)
    assert conversations.status_code == 200
    assert all(item["project_code"] == project_one.code for item in conversations.json())
    assert all(item["project_code"] != project_two.code for item in conversations.json())
    assert sessions.status_code == 200
    assert sessions.json() == []

    registration = (
        await db_session.execute(
            select(WebhookRegistration).where(
                WebhookRegistration.project_code == project_two.code
            )
        )
    ).scalar_one()
    assert registration is not None
    delete = await api_client.delete(
        f"/v1/reseller/text/webhooks/{registration.id}",
        headers=headers,
    )
    assert delete.status_code == 404


@pytest.mark.asyncio
async def test_legacy_text_route_remains_internal_alias(api_client, db_session, single_project, ada_mock):
    db_session.add(
        MessageLog(
            direction="inbound",
            project_code=single_project.code,
            business_number="94710000001",
            customer_number="94710000002",
            message_type="text",
            channel_type="text",
            payload="{}",
        )
    )
    await db_session.commit()

    response = await api_client.post(
        "/api/messages/text",
        headers={"X-Project-Code": "billing-test", "X-Project-Key": "billing-secret"},
        json={"to_number": "94710000002", "text": "hello"},
    )

    assert response.status_code == 200
    assert ada_mock.send_text.await_count == 1
