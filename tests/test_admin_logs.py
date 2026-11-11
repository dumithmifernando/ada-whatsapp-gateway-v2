import pytest

from app.models.entities import DeadLetter
from app.services.message_logger import log_message, update_status


ADMIN_HEADERS = {"X-Admin-Key": "replace-admin-key"}


@pytest.mark.asyncio
async def test_log_bundle_contains_status_history_and_failed_forward(
    api_client, db_session, single_project
):
    await log_message(
        db_session,
        direction="outbound",
        project_code="billing-test",
        business_number="94710000001",
        customer_number="94771234567",
        message_type="text",
        ada_message_id="log-message-1",
        status="accepted",
        payload={"text": "hello"},
    )
    await update_status(
        db_session,
        "log-message-1",
        "delivered",
        {"data": {"id": "log-message-1", "status": "delivered"}},
    )
    db_session.add(
        DeadLetter(
            project_code="billing-test",
            target_url="http://billing.test/api/whatsapp/incoming",
            business_number="94710000001",
            customer_number="94771234567",
            ada_message_id="log-message-1",
            attempts=3,
            error="connection refused",
            payload='{"text":"hello"}',
            status="pending",
        )
    )
    await db_session.commit()

    response = await api_client.get(
        "/api/admin/logs/log-message-1",
        headers=ADMIN_HEADERS,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["messages"][0]["status_history"][0]["status"] == "delivered"
    assert body["messages"][0]["failed_forwards"][0]["attempts"] == 3
    assert body["dead_letters"] == []


@pytest.mark.asyncio
async def test_log_bundle_exposes_unmatched_status_event(api_client, db_session):
    await update_status(
        db_session,
        "unknown-log-message",
        "failed",
        {"data": {"id": "unknown-log-message", "status": "failed"}},
    )

    response = await api_client.get("/api/admin/logs", headers=ADMIN_HEADERS)

    assert response.status_code == 200
    assert response.json()["status_events"][0]["ada_message_id"] == "unknown-log-message"