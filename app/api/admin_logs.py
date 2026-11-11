import json

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import require_admin_key
from app.db.session import get_db
from app.models.entities import DeadLetter, MessageLog, StatusEvent


router = APIRouter(
    prefix="/api/admin/logs",
    tags=["Admin"],
    dependencies=[Depends(require_admin_key)],
)


def _payload(value: str):
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


def _message_view(row: MessageLog, status_history: list[StatusEvent], failed_forwards: list[DeadLetter]):
    return {
        "id": row.id,
        "direction": row.direction,
        "project_code": row.project_code,
        "business_number": row.business_number,
        "customer_number": row.customer_number,
        "message_type": row.message_type,
        "ada_message_id": row.ada_message_id,
        "status": row.status,
        "payload": _payload(row.payload),
        "created_at": row.created_at.isoformat(),
        "status_history": [_status_view(event) for event in status_history],
        "failed_forwards": [_dead_letter_view(item) for item in failed_forwards],
    }


def _status_view(row: StatusEvent):
    return {
        "id": row.id,
        "event_key": row.event_key,
        "ada_message_id": row.ada_message_id,
        "status": row.status,
        "matched_log_id": row.matched_log_id,
        "payload": _payload(row.payload),
        "created_at": row.created_at.isoformat(),
    }


def _dead_letter_view(row: DeadLetter):
    return {
        "id": row.id,
        "project_code": row.project_code,
        "target_url": row.target_url,
        "business_number": row.business_number,
        "customer_number": row.customer_number,
        "ada_message_id": row.ada_message_id,
        "attempts": row.attempts,
        "error": row.error,
        "status": row.status,
        "payload": _payload(row.payload),
        "created_at": row.created_at.isoformat(),
    }


async def _bundle(db: AsyncSession, messages: list[MessageLog], dead_letters: list[DeadLetter], status_events: list[StatusEvent]):
    message_ids = {row.id for row in messages}
    ada_ids = {row.ada_message_id for row in messages if row.ada_message_id}
    status_by_message: dict[int, list[StatusEvent]] = {message_id: [] for message_id in message_ids}
    failures_by_message: dict[int, list[DeadLetter]] = {message_id: [] for message_id in message_ids}

    for event in status_events:
        if event.matched_log_id in status_by_message:
            status_by_message[event.matched_log_id].append(event)
    for failure in dead_letters:
        for message in messages:
            if failure.ada_message_id and failure.ada_message_id == message.ada_message_id:
                failures_by_message[message.id].append(failure)

    unmatched = [event for event in status_events if event.matched_log_id is None]
    return {
        "messages": [
            _message_view(row, status_by_message[row.id], failures_by_message[row.id])
            for row in messages
        ],
        "status_events": [_status_view(event) for event in unmatched],
        "dead_letters": [
            _dead_letter_view(row)
            for row in dead_letters
            if not row.ada_message_id or row.ada_message_id not in ada_ids
        ],
    }


@router.get("")
async def list_logs(
    direction: str | None = None,
    project_code: str | None = None,
    business_number: str | None = None,
    customer_number: str | None = None,
    status: str | None = None,
    ada_message_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    query = select(MessageLog).order_by(MessageLog.id.desc()).limit(limit).offset(offset)
    if direction:
        query = query.where(MessageLog.direction == direction)
    if project_code:
        query = query.where(MessageLog.project_code == project_code)
    if business_number:
        query = query.where(MessageLog.business_number == business_number)
    if customer_number:
        query = query.where(MessageLog.customer_number == customer_number)
    if status:
        query = query.where(MessageLog.status == status)
    if ada_message_id:
        query = query.where(MessageLog.ada_message_id == ada_message_id)
    messages = list((await db.execute(query)).scalars().all())

    status_query = select(StatusEvent).order_by(StatusEvent.id)
    if messages:
        status_query = status_query.where(
            or_(
                StatusEvent.matched_log_id.in_([row.id for row in messages]),
                StatusEvent.matched_log_id.is_(None),
            )
        )
    else:
        status_query = status_query.where(StatusEvent.matched_log_id.is_(None))
    if ada_message_id:
        status_query = status_query.where(StatusEvent.ada_message_id == ada_message_id)
    status_events = list((await db.execute(status_query)).scalars().all())

    dead_query = select(DeadLetter).order_by(DeadLetter.id.desc())
    if project_code:
        dead_query = dead_query.where(DeadLetter.project_code == project_code)
    if business_number:
        dead_query = dead_query.where(DeadLetter.business_number == business_number)
    if customer_number:
        dead_query = dead_query.where(DeadLetter.customer_number == customer_number)
    if ada_message_id:
        dead_query = dead_query.where(DeadLetter.ada_message_id == ada_message_id)
    dead_letters = list((await db.execute(dead_query)).scalars().all())
    return await _bundle(db, messages, dead_letters, status_events)


@router.get("/{message_id}")
async def get_log_bundle(message_id: str, db: AsyncSession = Depends(get_db)):
    messages = list((await db.execute(
        select(MessageLog).where(MessageLog.ada_message_id == message_id).order_by(MessageLog.id.desc())
    )).scalars().all())
    status_events = list((await db.execute(
        select(StatusEvent).where(StatusEvent.ada_message_id == message_id).order_by(StatusEvent.id)
    )).scalars().all())
    dead_letters = list((await db.execute(
        select(DeadLetter).where(DeadLetter.ada_message_id == message_id).order_by(DeadLetter.id.desc())
    )).scalars().all())
    if not messages and not status_events and not dead_letters:
        raise HTTPException(status_code=404, detail="Message log not found")
    return await _bundle(db, messages, dead_letters, status_events)