import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.encryption import decrypt
from app.db.session import SessionLocal
from app.models.entities import (
    CallPermission,
    CallSession,
    Project,
    ProjectNumberBinding,
    WhatsAppNumber,
)
from app.services.meta_adapter import cloud_api_statuses, cloud_api_to_ada
from app.services.message_logger import log_message, update_status
from app.services.project_forwarder import forward_to_project
from app.services.project_registry import get_project
from app.services.router_service import route_incoming
from app.models.entities import StatusEvent
from app.services.message_logger import status_event_key

logger = logging.getLogger(__name__)


def verify_signature(body: bytes, signature: str | None, secret: str | None) -> bool:
    if not secret:
        return True
    if not signature or not signature.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected)


def _secret(number: WhatsAppNumber) -> str | None:
    return decrypt(number.webhook_secret_enc) if number.webhook_secret_enc else None


def _changes(payload: dict) -> list[dict]:
    result = []
    for entry in payload.get("entry", []):
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes", []):
            if isinstance(change, dict):
                result.append(change)
    return result


def _first(value: Any) -> Any:
    return value[0] if isinstance(value, list) and value else value


def _peer(data: dict) -> tuple[str | None, str | None]:
    return (
        str(data["from"]) if data.get("from") is not None else (
            str(data["wa_id"]) if data.get("wa_id") is not None else None
        ),
        str(data["from_user_id"]) if data.get("from_user_id") is not None else (
            str(data["user_id"]) if data.get("user_id") is not None else None
        ),
    )


async def _number(db: AsyncSession, number_id: int) -> WhatsAppNumber:
    number = await db.get(WhatsAppNumber, number_id)
    if number is None or not number.enabled:
        raise ValueError("Sprout webhook number not found or disabled")
    return number


async def _dedupe(db: AsyncSession, identifier: str, status: str) -> bool:
    key = status_event_key(identifier, status)
    existing = (
        await db.execute(select(StatusEvent).where(StatusEvent.event_key == key))
    ).scalar_one_or_none()
    if existing:
        return True
    db.add(StatusEvent(
        event_key=key,
        ada_message_id=identifier,
        status=status,
        payload="{}",
    ))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return True
    return False


async def _bound_project(db: AsyncSession, number: WhatsAppNumber) -> Project | None:
    row = (
        await db.execute(
            select(ProjectNumberBinding)
            .options(selectinload(ProjectNumberBinding.project))
            .where(
                ProjectNumberBinding.whatsapp_number_id == number.id,
                ProjectNumberBinding.enabled.is_(True),
            )
            .order_by(ProjectNumberBinding.menu_order)
        )
    ).scalars().first()
    return row.project if row and row.project and row.project.enabled else None


async def _call_project(
    db: AsyncSession,
    number: WhatsAppNumber,
    peer_wa_id: str | None,
    peer_user_id: str | None,
) -> Project | None:
    peer = peer_wa_id or peer_user_id
    if peer:
        from app.services.session_manager import get_active_session

        session = await get_active_session(db, number.business_number, peer)
        if session:
            project = await get_project(db, session.active_project_code)
            if project and project.enabled:
                return project
    return await _bound_project(db, number)


def _event_payload(
    number: WhatsAppNumber,
    event_type: str,
    event_id: str,
    *,
    peer_wa_id: str | None = None,
    peer_user_id: str | None = None,
    raw: dict,
    text: str | None = None,
) -> dict:
    return {
        "sprout_event_type": event_type,
        "sprout_event_id": event_id,
        "accountNo": number.business_number,
        "peer_wa_id": peer_wa_id,
        "peer_user_id": peer_user_id,
        "text": text,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "raw": raw,
    }


async def _forward_event(
    db: AsyncSession,
    project: Project | None,
    payload: dict,
    *,
    fast: bool = False,
) -> None:
    if project is None:
        return
    await forward_to_project(
        db,
        project,
        payload,
        max_attempts=2 if fast else 3,
        timeout_seconds=3 if fast else 20,
        record_failure=not fast,
    )


async def _permission(
    db: AsyncSession,
    number: WhatsAppNumber,
    message: dict,
) -> None:
    interactive = message.get("interactive") or {}
    reply = interactive.get("call_permission_reply") or {}
    peer_wa_id, peer_user_id = _peer(message)
    peer = peer_user_id or peer_wa_id
    if not peer:
        return
    message_id = str(message.get("id") or f"{number.id}:{peer}")
    if await _dedupe(db, message_id, "call.permission"):
        return
    status = str(reply.get("response") or reply.get("status") or "").lower()
    status = "accepted" if status in {"accept", "accepted", "allow"} else "rejected"
    expiration = reply.get("expiration_timestamp")
    expires_at = None
    if not reply.get("is_permanent") and expiration is not None:
        expires_at = datetime.fromtimestamp(int(expiration), tz=timezone.utc)
    row = await db.get(CallPermission, {"number_id": number.id, "peer": peer})
    if row is None:
        row = CallPermission(number_id=number.id, peer=peer)
        db.add(row)
    row.status = status
    row.expires_at = expires_at
    await db.commit()
    project = await _call_project(db, number, peer_wa_id, peer_user_id)
    await _forward_event(
        db,
        project,
        _event_payload(
            number,
            "call.permission",
            message_id,
            peer_wa_id=peer_wa_id,
            peer_user_id=peer_user_id,
            raw=message,
            text=status,
        ),
    )


async def _connect(db: AsyncSession, number: WhatsAppNumber, call: dict) -> None:
    call_id = str(call.get("id") or "")
    if not call_id or await _dedupe(db, call_id, "connect"):
        return
    peer_wa_id, peer_user_id = _peer(call)
    direction = str(call.get("direction") or "").upper()
    project = await _call_project(db, number, peer_wa_id, peer_user_id)
    row = await db.get(CallSession, call_id)
    if row is None:
        row = CallSession(call_id=call_id, number_id=number.id)
        db.add(row)
    row.project_code = project.code if project else None
    row.direction = direction
    row.peer_wa_id = peer_wa_id
    row.peer_user_id = peer_user_id
    row.status = "CONNECTING"
    await db.commit()
    event_type = "call.connect" if direction == "USER_INITIATED" else "call.answer"
    await _forward_event(
        db,
        project,
        _event_payload(
            number,
            event_type,
            call_id,
            peer_wa_id=peer_wa_id,
            peer_user_id=peer_user_id,
            raw=call,
        ),
        fast=direction == "USER_INITIATED",
    )


async def _terminate(db: AsyncSession, number: WhatsAppNumber, call: dict) -> None:
    call_id = str(call.get("id") or "")
    if not call_id or await _dedupe(db, call_id, "terminate"):
        return
    row = await db.get(CallSession, call_id)
    if row is None:
        row = CallSession(call_id=call_id, number_id=number.id)
        db.add(row)
    row.status = str(_first(call.get("status")) or "TERMINATED")
    row.ended_at = datetime.now(timezone.utc)
    row.duration = call.get("duration")
    errors = call.get("errors") or []
    if errors and isinstance(errors, list):
        code = errors[0].get("code") if isinstance(errors[0], dict) else errors[0]
        row.error_code = int(code) if str(code).isdigit() else None
    await db.commit()
    project = await get_project(db, row.project_code) if row.project_code else await _bound_project(db, number)
    await _forward_event(
        db,
        project,
        _event_payload(number, "call.terminate", call_id, raw=call),
    )


async def _call_status(db: AsyncSession, number: WhatsAppNumber, status: dict) -> None:
    call_id = str(status.get("id") or "")
    value = str(_first(status.get("status") or status.get("state")) or "")
    if not call_id or await _dedupe(db, call_id, value):
        return
    row = await db.get(CallSession, call_id)
    if row is None:
        row = CallSession(call_id=call_id, number_id=number.id)
        db.add(row)
    row.status = value
    await db.commit()
    project = await get_project(db, row.project_code) if row.project_code else await _bound_project(db, number)
    await _forward_event(
        db,
        project,
        _event_payload(number, "call.status", call_id, raw=status, text=value),
    )


async def process_sprout_payload(number_id: int, payload: dict) -> None:
    async with SessionLocal() as db:
        number = await _number(db, number_id)
        for change in _changes(payload):
            field = change.get("field")
            value = change.get("value") or {}
            if not isinstance(value, dict):
                continue
            if field == "messages":
                envelope = {"object": "whatsapp_business_account", "entry": [{"changes": [change]}]}
                routable_messages = []
                for message in value.get("messages", []):
                    if isinstance(message, dict):
                        interactive = message.get("interactive") or {}
                        if interactive.get("call_permission_reply") is not None:
                            await _permission(db, number, message)
                        else:
                            routable_messages.append(message)
                if routable_messages != value.get("messages", []):
                    change = dict(change)
                    change["value"] = dict(value)
                    change["value"]["messages"] = routable_messages
                    envelope = {"object": "whatsapp_business_account", "entry": [{"changes": [change]}]}
                for item in cloud_api_to_ada(envelope):
                    message_id = (
                        item.get("data", {}).get("id")
                        if isinstance(item.get("data"), dict)
                        else None
                    )
                    try:
                        await log_message(
                            db,
                            direction="inbound",
                            payload=item,
                            business_number=item.get("accountNo") or number.business_number,
                            customer_number=item.get("fromNo") or item.get("data", {}).get("custNo"),
                            message_type=item.get("type"),
                            ada_message_id=str(message_id) if message_id else None,
                            status="received",
                        )
                    except IntegrityError:
                        await db.rollback()
                        continue
                    await route_incoming(db, item)
                for item in cloud_api_statuses(envelope):
                    if item["data"].get("id") and item["data"].get("status"):
                        await update_status(db, item["data"]["id"], item["data"]["status"], item)
            elif field == "calls":
                for call in value.get("calls", []):
                    if not isinstance(call, dict):
                        continue
                    event = str(call.get("event") or "").lower()
                    if event == "connect":
                        await _connect(db, number, call)
                    elif event == "terminate":
                        await _terminate(db, number, call)
                for status in value.get("statuses", []):
                    if isinstance(status, dict) and str(status.get("type") or "").lower() == "call":
                        await _call_status(db, number, status)
