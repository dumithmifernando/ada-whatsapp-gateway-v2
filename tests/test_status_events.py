import pytest
from sqlalchemy import select

from app.models.entities import MessageLog, StatusEvent
from app.services.message_logger import log_message, update_status


@pytest.mark.asyncio
async def test_status_event_updates_log_and_duplicate_is_ignored(db_session):
    await log_message(
        db_session,
        direction="outbound",
        project_code="billing-test",
        payload={"text": "hello"},
        ada_message_id="ada-message-1",
        status="accepted",
    )

    first = await update_status(
        db_session,
        "ada-message-1",
        "delivered",
        {"eventType": "MessageStatus", "data": {"id": "ada-message-1", "status": "delivered"}},
    )
    second = await update_status(
        db_session,
        "ada-message-1",
        "delivered",
        {"eventType": "MessageStatus", "data": {"id": "ada-message-1", "status": "delivered"}},
    )

    assert first == {"processed": True, "duplicate": False, "matched": True, "event_id": 1}
    assert second["duplicate"] is True
    assert second["matched"] is True
    assert len((await db_session.execute(select(StatusEvent))).scalars().all()) == 1
    log = (await db_session.execute(select(MessageLog))).scalar_one()
    assert log.status == "delivered"


@pytest.mark.asyncio
async def test_unmatched_status_event_is_stored_without_log(db_session):
    result = await update_status(
        db_session,
        "unknown-message",
        "failed",
        {"eventType": "MessageStatus", "data": {"id": "unknown-message", "status": "failed"}},
    )

    assert result["processed"] is True
    assert result["duplicate"] is False
    assert result["matched"] is False
    event = (await db_session.execute(select(StatusEvent))).scalar_one()
    assert event.ada_message_id == "unknown-message"
    assert event.matched_log_id is None