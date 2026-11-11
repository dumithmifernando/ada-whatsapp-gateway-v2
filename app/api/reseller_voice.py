from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import TenantContext, require_quota, require_scope
from app.db.session import get_db
from app.models.schemas import (
    VoiceCallRequest,
    VoicePermissionRequest,
    VoiceSendRequest,
    VoiceSynthesizeRequest,
    VoiceTranscribeRequest,
)
from app.services import voice_api
from app.services import provider_api


router = APIRouter(
    prefix="/v1/reseller/voice",
    tags=["Reseller-Voice"],
    dependencies=[Depends(require_quota("reseller:voice"))],
)


def _tenant(tenant: TenantContext):
    if tenant.project is None or tenant.reseller is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="A reseller tenant is required")
    return tenant


@router.get("/settings")
async def get_settings(
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("reseller:voice")),
):
    number, provider = await provider_api.project_number(db, _tenant(tenant).project, business_number)
    return await provider.get_call_settings(number)


@router.post("/settings")
async def set_settings(
    body: dict,
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("reseller:voice")),
):
    number, provider = await provider_api.project_number(db, _tenant(tenant).project, business_number)
    return await provider.set_call_settings(number, body)


@router.get("/permissions")
async def get_permission(
    user_wa_id: str,
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("reseller:voice")),
):
    number, provider = await provider_api.project_number(db, _tenant(tenant).project, business_number)
    return await provider.get_call_permission(number, user_wa_id)


@router.post("/permission-request")
async def permission_request(
    request: VoicePermissionRequest,
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("reseller:voice")),
):
    number, provider = await provider_api.project_number(db, _tenant(tenant).project, business_number)
    body = request.body or request.template or {
        "to": request.to,
        "type": "interactive",
        "interactive": {"type": "call_permission_request"},
    }
    body.setdefault("to", request.to.lstrip("+"))
    return (await provider.send_message(number, {"operation": "raw", "request": body}))[0]


@router.post("/calls")
async def calls(
    request: VoiceCallRequest,
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("reseller:voice")),
):
    context = _tenant(tenant)
    return await provider_api.call_action(
        db,
        context.project,
        request,
        business_number,
        reseller_code=context.reseller.name if context.reseller else None,
    )


@router.post("/transcribe")
async def transcribe(request: VoiceTranscribeRequest, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_quota("reseller:voice"))):
    return await voice_api.transcribe(_tenant(tenant).project, request, db, background_tasks)


@router.post("/synthesize")
async def synthesize(request: VoiceSynthesizeRequest, db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_quota("reseller:voice"))):
    return await voice_api.synthesize(_tenant(tenant).project, request, db)


@router.post("/send")
async def send(request: VoiceSendRequest, db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_quota("reseller:voice"))):
    return await voice_api.send(_tenant(tenant).project, request, db)


@router.get("/voices")
async def voices(tenant: TenantContext = Depends(require_scope("reseller:voice"))):
    _tenant(tenant)
    from app.core.config import settings
    return {"voices": [{"language": code, "provider": "configured"} for code in settings.voice_language_codes]}


@router.get("/jobs/{job_id}")
async def job(job_id: int, db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_scope("reseller:voice"))):
    return await voice_api.get_job(db, _tenant(tenant).project, job_id)
