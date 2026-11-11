import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import (
    ConversationSession,
    DeadLetter,
    MessageLog,
    Project,
    StatusEvent,
    WebhookRegistration,
    WhatsAppNumber,
)
from app.models.schemas import (
    ButtonRequest,
    ListRequest,
    ListRequest,
    MediaRequest,
    SendMessageRequest,
    TemplateRequest,
    TextRequest,
    WebhookRegistrationRequest,
)
from app.services.ada_client import ada_client
from app.providers.ada import AdaProvider
from app.providers.factory import get_provider
from app.services.message_logger import has_recent_inbound, log_message
from app.services.project_registry import resolve_sender_for_project
from app.services.metering import record_usage


def first_message_id(result: dict) -> str | None:
    data = result.get("data")
    return str(data[0]) if isinstance(data, list) and data else None


async def _provider_for_sender(db: AsyncSession, sender: str):
    number = (
        await db.execute(select(WhatsAppNumber).where(WhatsAppNumber.business_number == sender))
    ).scalar_one_or_none()
    if number is None:
        raise HTTPException(status_code=404, detail="WhatsApp number not found")
    provider = get_provider(number)
    if isinstance(provider, AdaProvider):
        provider.client = ada_client
    return number, provider


async def require_open_window(db: AsyncSession, sender: str, customer: str) -> None:
    if not await has_recent_inbound(db, sender, customer):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "SESSION_EXPIRED",
                "message": "The 24-hour customer-service window has expired; use a template",
            },
        )


async def send_message(
    db: AsyncSession,
    project: Project,
    request: SendMessageRequest,
) -> dict:
    sender = await resolve_sender_for_project(db, project, request.from_number)
    number, provider = await _provider_for_sender(db, sender)
    message_type = request.type
    if message_type == "text":
        typed = TextRequest(to_number=request.to_number, from_number=request.from_number, text=request.text or "", channel=request.channel)
        await require_open_window(db, sender, request.to_number)
        result, payload = await provider.send_message(number, {"operation": "text", "request": typed})
    elif message_type == "template":
        typed = TemplateRequest(
            to_number=request.to_number, from_number=request.from_number,
            template_name=request.template_name or "", template_lang=request.template_lang,
            template_data=request.template_data, header_type=request.header_type,
            header=request.header, template_button=request.template_button,
        )
        result, payload = await provider.send_message(number, {"operation": "template", "request": typed})
    elif message_type == "list":
        await require_open_window(db, sender, request.to_number)
        result, payload = await provider.send_message(
            number,
            {"operation": "list", "request": ListRequest(
                to_number=request.to_number,
                text=request.text or "",
                list_title=request.list_title or "",
                items=request.items,
                channel=request.channel,
            )},
        )
    else:
        await require_open_window(db, sender, request.to_number)
        typed = ButtonRequest(
            to_number=request.to_number, from_number=request.from_number,
            text=request.text or "", buttons=request.buttons, header_type=request.header_type,
            header=request.header, footer=request.footer, channel=request.channel,
        )
        result, payload = await provider.send_message(number, {"operation": "button", "request": typed})
    await log_message(
        db, direction="outbound", project_code=project.code, payload=payload,
        business_number=sender, customer_number=request.to_number,
        message_type=message_type, channel_type="text",
        ada_message_id=first_message_id(result), status="accepted",
    )
    await record_usage(db, project, channel_type="text", units=1, unit_type="message")
    return result


async def send_media(db: AsyncSession, project: Project, request: MediaRequest) -> dict:
    sender = await resolve_sender_for_project(db, project, request.from_number)
    number, provider = await _provider_for_sender(db, sender)
    await require_open_window(db, sender, request.to_number)
    result, payload = await provider.send_message(number, {"operation": "media", "request": request})
    await log_message(
        db, direction="outbound", project_code=project.code, payload=payload,
        business_number=sender, customer_number=request.to_number,
        message_type="media", channel_type="text",
        ada_message_id=first_message_id(result), status="accepted",
    )
    await record_usage(db, project, channel_type="text", units=1, unit_type="message")
    return result


async def get_status(db: AsyncSession, project: Project, message_id: str, reseller_id: int | None) -> dict:
    query = select(MessageLog).join(Project, Project.code == MessageLog.project_code).where(
        MessageLog.ada_message_id == message_id,
        Project.id == project.id,
    )
    if reseller_id is not None:
        query = query.where(Project.api_key_reseller_id == reseller_id)
    if (await db.execute(query)).scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Message log not found")
    sender = await resolve_sender_for_project(db, project)
    number, provider = await _provider_for_sender(db, sender)
    return await provider.get_status(message_id)


def log_view(row: MessageLog) -> dict:
    try:
        payload = json.loads(row.payload)
    except json.JSONDecodeError:
        payload = row.payload
    return {
        "id": row.id,
        "direction": row.direction,
        "project_code": row.project_code,
        "business_number": row.business_number,
        "customer_number": row.customer_number,
        "message_type": row.message_type,
        "channel_type": row.channel_type,
        "ada_message_id": row.ada_message_id,
        "status": row.status,
        "payload": payload,
        "created_at": row.created_at.isoformat(),
    }


def session_view(row: ConversationSession) -> dict:
    return {
        "id": row.id,
        "business_number": row.business_number,
        "customer_number": row.customer_number,
        "active_project_code": row.active_project_code,
        "status": row.status,
        "created_at": row.created_at.isoformat(),
        "last_activity_at": row.last_activity_at.isoformat(),
        "expires_at": row.expires_at.isoformat(),
    }


async def list_logs(
    db: AsyncSession,
    project: Project,
    *,
    reseller_id: int | None,
    limit: int,
    offset: int,
) -> list[MessageLog]:
    query = select(MessageLog).join(Project, Project.code == MessageLog.project_code)
    query = query.where(Project.id == project.id)
    if reseller_id is not None:
        query = query.where(Project.api_key_reseller_id == reseller_id)
    query = query.order_by(MessageLog.id.desc()).limit(limit).offset(offset)
    return list((await db.execute(query)).scalars().all())


async def list_sessions(
    db: AsyncSession,
    project: Project,
    reseller_id: int | None,
) -> list[ConversationSession]:
    query = select(ConversationSession).join(
        Project, Project.code == ConversationSession.active_project_code
    ).where(Project.id == project.id)
    if reseller_id is not None:
        query = query.where(Project.api_key_reseller_id == reseller_id)
    return list((await db.execute(query.order_by(ConversationSession.id.desc()))).scalars().all())


async def list_conversations(db: AsyncSession, project: Project, reseller_id: int | None) -> list[dict[str, Any]]:
    rows = await list_logs(db, project, reseller_id=reseller_id, limit=500, offset=0)
    return [
        {
            "business_number": row.business_number,
            "customer_number": row.customer_number,
            "project_code": row.project_code,
            "last_message_id": row.ada_message_id,
            "last_activity_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


def registration_view(row: WebhookRegistration) -> dict:
    return {
        "id": row.id,
        "project_code": row.project_code,
        "callback_url": row.callback_url,
        "events": json.loads(row.events_json or "[]"),
        "enabled": row.enabled,
        "created_at": row.created_at.isoformat(),
    }


async def register_webhook(db: AsyncSession, project: Project, request: WebhookRegistrationRequest) -> dict:
    row = WebhookRegistration(
        project_code=project.code,
        callback_url=request.callback_url,
        events_json=json.dumps(request.events),
        secret=request.secret,
        enabled=request.enabled,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return registration_view(row)


async def list_webhooks(db: AsyncSession, project: Project) -> list[dict]:
    rows = (await db.execute(
        select(WebhookRegistration)
        .where(WebhookRegistration.project_code == project.code)
        .order_by(WebhookRegistration.id.desc())
    )).scalars().all()
    return [registration_view(row) for row in rows]


async def delete_webhook(db: AsyncSession, project: Project, webhook_id: int) -> None:
    row = (await db.execute(
        select(WebhookRegistration).where(
            WebhookRegistration.id == webhook_id,
            WebhookRegistration.project_code == project.code,
        )
    )).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Webhook registration not found")
    await db.delete(row)
    await db.commit()
