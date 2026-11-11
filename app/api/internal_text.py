from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import TenantContext, require_scope
from app.db.session import get_db
from app.models.schemas import MediaRequest, SendMessageRequest, WebhookRegistrationRequest
from app.services import text_api
from app.services import provider_api


router = APIRouter(
    prefix="/v1/internal/text",
    tags=["Internal-Text"],
    dependencies=[Depends(require_scope("internal:text"))],
)


def tenant_from_context(tenant: TenantContext) -> TenantContext:
    return tenant


@router.get("/templates")
async def list_templates(
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    return await provider_api.list_templates(db, tenant.project, {"page": 1}, business_number)


@router.post("/templates")
async def create_template(
    body: dict = Body(...),
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    return await provider_api.create_template(db, tenant.project, body, business_number)


@router.put("/templates/{template_id}")
async def edit_template(
    template_id: str,
    body: dict = Body(...),
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    return await provider_api.edit_template(db, tenant.project, template_id, body, business_number)


@router.delete("/templates/{template_id}")
async def delete_template(
    template_id: str,
    name: str | None = Query(default=None),
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    return await provider_api.delete_template(db, tenant.project, template_id, name, business_number)


@router.post("/messages/send")
async def send_message(
    request: SendMessageRequest,
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    return await text_api.send_message(db, tenant.project, request)


@router.post("/messages/media")
async def send_media(
    request: MediaRequest,
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    return await text_api.send_media(db, tenant.project, request)


@router.get("/messages/{message_id}/status")
async def status(
    message_id: str,
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    return await text_api.get_status(db, tenant.project, message_id, None)


@router.get("/sessions")
async def sessions(
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    return [text_api.session_view(row) for row in await text_api.list_sessions(db, tenant.project, None)]


@router.get("/conversations")
async def conversations(
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    return await text_api.list_conversations(db, tenant.project, None)


@router.post("/webhooks")
async def create_webhook(
    request: WebhookRegistrationRequest,
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    return await text_api.register_webhook(db, tenant.project, request)


@router.get("/webhooks")
async def list_webhooks(
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    return await text_api.list_webhooks(db, tenant.project)


@router.delete("/webhooks/{webhook_id}")
async def delete_webhook(
    webhook_id: int,
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:text")),
):
    await text_api.delete_webhook(db, tenant.project, webhook_id)
    return {"ok": True}
