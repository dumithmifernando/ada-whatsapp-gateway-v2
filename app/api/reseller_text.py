from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import TenantContext, require_quota, require_scope
from app.db.session import get_db
from app.models.schemas import MediaRequest, SendMessageRequest, WebhookRegistrationRequest
from app.services import text_api
from app.services import provider_api


router = APIRouter(
    prefix="/v1/reseller/text",
    tags=["Reseller-Text"],
    dependencies=[Depends(require_quota("reseller:text"))],
)


def _project(tenant: TenantContext):
    if tenant.project is None or tenant.reseller is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="A reseller tenant is required")
    return tenant.project, tenant.reseller.id


@router.get("/templates")
async def list_templates(
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("reseller:text")),
):
    project, _ = _project(tenant)
    return await provider_api.list_templates(db, project, {"page": 1}, business_number)


@router.post("/templates")
async def create_template(
    body: dict = Body(...),
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("reseller:text")),
):
    project, _ = _project(tenant)
    return await provider_api.create_template(db, project, body, business_number)


@router.put("/templates/{template_id}")
async def edit_template(
    template_id: str,
    body: dict = Body(...),
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("reseller:text")),
):
    project, _ = _project(tenant)
    return await provider_api.edit_template(db, project, template_id, body, business_number)


@router.delete("/templates/{template_id}")
async def delete_template(
    template_id: str,
    name: str | None = Query(default=None),
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("reseller:text")),
):
    project, _ = _project(tenant)
    return await provider_api.delete_template(db, project, template_id, name, business_number)


@router.post("/messages/send")
async def send_message(request: SendMessageRequest, db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_quota("reseller:text"))):
    project, _ = _project(tenant)
    return await text_api.send_message(db, project, request)


@router.post("/messages/media")
async def send_media(request: MediaRequest, db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_quota("reseller:text"))):
    project, _ = _project(tenant)
    return await text_api.send_media(db, project, request)


@router.get("/messages/{message_id}/status")
async def status(message_id: str, db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_scope("reseller:text"))):
    project, reseller_id = _project(tenant)
    return await text_api.get_status(db, project, message_id, reseller_id)


@router.get("/sessions")
async def sessions(db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_scope("reseller:text"))):
    project, reseller_id = _project(tenant)
    return [text_api.session_view(row) for row in await text_api.list_sessions(db, project, reseller_id)]


@router.get("/conversations")
async def conversations(db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_scope("reseller:text"))):
    project, reseller_id = _project(tenant)
    return await text_api.list_conversations(db, project, reseller_id)


@router.post("/webhooks")
async def create_webhook(request: WebhookRegistrationRequest, db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_scope("reseller:text"))):
    project, _ = _project(tenant)
    return await text_api.register_webhook(db, project, request)


@router.get("/webhooks")
async def list_webhooks(db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_scope("reseller:text"))):
    project, _ = _project(tenant)
    return await text_api.list_webhooks(db, project)


@router.delete("/webhooks/{webhook_id}")
async def delete_webhook(webhook_id: int, db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_scope("reseller:text"))):
    project, _ = _project(tenant)
    await text_api.delete_webhook(db, project, webhook_id)
    return {"ok": True}
