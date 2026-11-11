import hashlib
import json

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime, timedelta, timezone
from app.models.entities import MessageLog, StatusEvent


async def log_message(
    db: AsyncSession,
    *,
    direction: str,
    payload: dict,
    project_code: str | None = None,
    business_number: str | None = None,
    customer_number: str | None = None,
    message_type: str | None = None,
    channel_type: str | None = None,
    ada_message_id: str | None = None,
    status: str | None = None,
):
    row = MessageLog(
        direction=direction,
        project_code=project_code,
        business_number=business_number,
        customer_number=customer_number,
        message_type=message_type,
        channel_type=channel_type or ("voice" if message_type == "voice" else "text"),
        ada_message_id=ada_message_id,
        status=status,
        payload=json.dumps(payload, ensure_ascii=False),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


def status_event_key(ada_message_id: str, status: str) -> str:
    value = f"{ada_message_id}\0{status}".encode("utf-8")
    return hashlib.sha256(value).hexdigest()


async def update_status(db: AsyncSession, ada_message_id: str, status: str, payload: dict):
    event_key = status_event_key(ada_message_id, status)
    existing_event = await db.execute(
        select(StatusEvent).where(StatusEvent.event_key == event_key)
    )
    existing = existing_event.scalar_one_or_none()
    if existing:
        return {
            "processed": True,
            "duplicate": True,
            "matched": existing.matched_log_id is not None,
            "event_id": existing.id,
        }

    q = await db.execute(
        select(MessageLog)
        .where(MessageLog.ada_message_id == ada_message_id)
        .order_by(MessageLog.id.desc())
    )
    row = q.scalars().first()
    ranking = {"accepted": 0, "sent": 1, "delivered": 2, "read": 3, "failed": 99}
    if row and (status == "failed" or ranking.get(status, 0) >= ranking.get(row.status or "", 0)):
        row.status = status
        row.payload = json.dumps(payload, ensure_ascii=False)

    event = StatusEvent(
        event_key=event_key,
        ada_message_id=ada_message_id,
        status=status,
        matched_log_id=row.id if row else None,
        payload=json.dumps(payload, ensure_ascii=False),
    )
    db.add(event)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        duplicate_event = await db.execute(
            select(StatusEvent).where(StatusEvent.event_key == event_key)
        )
        duplicate = duplicate_event.scalar_one()
        return {
            "processed": True,
            "duplicate": True,
            "matched": duplicate.matched_log_id is not None,
            "event_id": duplicate.id,
        }


    await db.refresh(event)
    return {
        "processed": True,
        "duplicate": False,
        "matched": row is not None,
        "event_id": event.id,
    }


async def has_recent_inbound(db: AsyncSession, business_number: str, customer_number: str) -> bool:
    result = await db.execute(
        select(MessageLog.id).where(
            MessageLog.direction == "inbound",
            MessageLog.business_number == business_number,
            MessageLog.customer_number == customer_number,
            MessageLog.created_at >= datetime.now(timezone.utc) - timedelta(hours=24),
        ).limit(1)
    )
    return result.scalar_one_or_none() is not None
