import json
from datetime import datetime

import pytest
from sqlalchemy import select

from app.core.key_hashing import hash_api_key
from app.core.config import settings
from app.models.entities import MessageLog, Project, Reseller, UsageEvent


@pytest.mark.asyncio
async def test_reseller_monthly_quota_returns_429(api_client, db_session):
    reseller = Reseller(name="Quota reseller", monthly_quota=1)
    db_session.add(reseller)
    await db_session.flush()
    project = Project(
        code="quota-project",
        name="Quota project",
        base_url="http://quota.test",
        tenant_type="reseller",
        api_key_hash=hash_api_key("quota-secret"),
        api_key_scopes_json='["reseller:text"]',
        api_key_reseller_id=reseller.id,
    )
    db_session.add(project)
    await db_session.flush()
    db_session.add(
        UsageEvent(
            tenant_type="reseller",
            tenant_id=project.id,
            reseller_id=reseller.id,
            channel_type="text",
            units=1,
            unit_type="message",
            created_at=datetime.utcnow(),
        )
    )
    await db_session.commit()

    response = await api_client.post(
        "/v1/reseller/text/messages/send",
        headers={"X-Project-Code": project.code, "X-Project-Key": "quota-secret"},
        json={"type": "text", "to_number": "94710000002", "text": "hello"},
    )

    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "MONTHLY_QUOTA_EXCEEDED"


@pytest.mark.asyncio
async def test_successful_send_records_one_message_usage(api_client, db_session, single_project, ada_mock):
    db_session.add(
        MessageLog(
            direction="inbound",
            project_code=single_project.code,
            business_number="94710000001",
            customer_number="94710000002",
            message_type="text",
            channel_type="text",
            payload=json.dumps({"text": "inbound"}),
        )
    )
    await db_session.commit()

    response = await api_client.post(
        "/v1/internal/text/messages/send",
        headers={"X-Project-Code": "billing-test", "X-Project-Key": "billing-secret"},
        json={"type": "text", "to_number": "94710000002", "text": "hello"},
    )

    assert response.status_code == 200
    events = (await db_session.execute(
        select(UsageEvent).where(UsageEvent.tenant_id == single_project.id)
    )).scalars().all()
    assert [(event.units, event.unit_type, event.channel_type) for event in events] == [
        (1, "message", "text")
    ]


@pytest.mark.asyncio
async def test_reseller_usage_only_returns_own_events(api_client, db_session):
    first = Reseller(name="First", monthly_quota=10)
    second = Reseller(name="Second", monthly_quota=10)
    db_session.add_all([first, second])
    await db_session.flush()
    project = Project(
        code="usage-project",
        name="Usage project",
        base_url="http://usage.test",
        tenant_type="reseller",
        api_key_hash=hash_api_key("usage-secret"),
        api_key_scopes_json='["reseller:text"]',
        api_key_reseller_id=first.id,
    )
    db_session.add(project)
    await db_session.flush()
    db_session.add_all([
        UsageEvent(tenant_type="reseller", tenant_id=project.id, reseller_id=first.id, channel_type="text", units=2, unit_type="message"),
        UsageEvent(tenant_type="reseller", tenant_id=999, reseller_id=second.id, channel_type="voice", units=4, unit_type="voice_second"),
    ])
    await db_session.commit()

    response = await api_client.get(
        "/v1/reseller/usage",
        headers={"X-Project-Code": project.code, "X-Project-Key": "usage-secret"},
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["reseller_id"] == first.id


@pytest.mark.asyncio
async def test_reseller_rate_limit_uses_plan_limit(api_client, db_session, monkeypatch):
    reseller = Reseller(name="Limited", plan="standard", monthly_quota=10)
    db_session.add(reseller)
    await db_session.flush()
    project = Project(
        code="limited-project",
        name="Limited project",
        base_url="http://limited.test",
        tenant_type="reseller",
        api_key_hash=hash_api_key("limited-secret"),
        api_key_scopes_json='["reseller:text"]',
        api_key_reseller_id=reseller.id,
    )
    db_session.add(project)
    await db_session.commit()
    monkeypatch.setattr(settings, "rate_limit_requests", 0)
    monkeypatch.setattr(settings, "reseller_rate_limit_standard", 1)

    headers = {"X-Project-Code": project.code, "X-Project-Key": "limited-secret"}
    first = await api_client.get("/v1/reseller/usage", headers=headers)
    second = await api_client.get("/v1/reseller/usage", headers=headers)

    assert first.status_code == 200
    assert second.status_code == 429
