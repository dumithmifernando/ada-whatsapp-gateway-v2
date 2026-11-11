from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import TenantContext, require_scope
from app.db.session import get_db
from app.models.schemas import (
    ButtonRequest,
    ListRequest,
    MediaRequest,
    MultiMessageRequest,
    TemplateRequest,
    TextRequest,
)
from app.services import text_api
from app.providers.ada import AdaProvider
from app.providers.factory import get_provider
from app.services.project_registry import get_number


router = APIRouter(prefix="/api/messages", tags=["messages"])
ada_client = text_api.ada_client


def _use_legacy_ada_client():
    text_api.ada_client = ada_client


def _send_request_from_text(req: TextRequest) -> dict:
    return {
        "type": "text",
        "to_number": req.to_number,
        "from_number": req.from_number,
        "text": req.text,
        "channel": req.channel,
    }


@router.post("/template", deprecated=True)
async def send_template(
    req: TemplateRequest,
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    _use_legacy_ada_client()
    from app.models.schemas import SendMessageRequest
    return await text_api.send_message(
        db, tenant.project,
        SendMessageRequest(
            type="template", to_number=req.to_number, from_number=req.from_number,
            template_name=req.template_name, template_lang=req.template_lang,
            template_data=req.template_data, header_type=req.header_type,
            header=req.header, template_button=req.template_button,
        ),
    )


@router.post("/text", deprecated=True)
async def send_text(
    req: TextRequest,
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    _use_legacy_ada_client()
    from app.models.schemas import SendMessageRequest
    return await text_api.send_message(db, tenant.project, SendMessageRequest(**_send_request_from_text(req)))


@router.post("/list", deprecated=True)
async def send_list(
    req: ListRequest,
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    _use_legacy_ada_client()
    from app.models.schemas import SendMessageRequest
    return await text_api.send_message(
        db, tenant.project,
        SendMessageRequest(
            type="list", to_number=req.to_number, from_number=req.from_number,
            text=req.text, channel=req.channel, list_title=req.list_title, items=req.items,
        ),
    )


@router.post("/button", deprecated=True)
async def send_button(
    req: ButtonRequest,
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    _use_legacy_ada_client()
    from app.models.schemas import SendMessageRequest
    return await text_api.send_message(
        db, tenant.project,
        SendMessageRequest(
            type="button", to_number=req.to_number, from_number=req.from_number,
            text=req.text, channel=req.channel, buttons=req.buttons,
            header_type=req.header_type, header=req.header, footer=req.footer,
        ),
    )


@router.post("/media", deprecated=True)
async def send_media(
    req: MediaRequest,
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    _use_legacy_ada_client()
    return await text_api.send_media(db, tenant.project, req)


@router.post("/multiple", deprecated=True)
async def send_multiple(
    req: MultiMessageRequest,
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    _use_legacy_ada_client()
    from app.services.project_registry import resolve_sender_for_project
    from app.services.message_logger import log_message
    sender = await resolve_sender_for_project(db, tenant.project, req.from_number)
    await text_api.require_open_window(db, sender, req.to_number)
    number = await get_number(db, sender)
    if number is None:
        raise HTTPException(status_code=404, detail="WhatsApp number not found")
    provider = get_provider(number)
    if isinstance(provider, AdaProvider):
        provider.client = text_api.ada_client
    result, payload = await provider.send_message(number, {"operation": "multiple", "request": req})
    await log_message(
        db, direction="outbound", project_code=tenant.project.code, payload=payload,
        business_number=sender, customer_number=req.to_number,
        message_type="msgList", channel_type="text", status="accepted",
    )
    return result


@router.get("/{msg_id}/status", deprecated=True)
async def status(
    msg_id: str,
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    return await text_api.get_status(db, tenant.project, msg_id, None)
