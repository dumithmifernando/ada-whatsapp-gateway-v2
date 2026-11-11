from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import TenantContext, require_scope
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
    prefix="/v1/internal/voice",
    tags=["Internal-Voice"],
    dependencies=[Depends(require_scope("internal:voice"))],
)


@router.get("/settings")
async def get_settings(
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:voice")),
):
    number, provider = await provider_api.project_number(db, tenant.project, business_number)
    return await provider.get_call_settings(number)


@router.post("/settings")
async def set_settings(
    body: dict,
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:voice")),
):
    number, provider = await provider_api.project_number(db, tenant.project, business_number)
    return await provider.set_call_settings(number, body)


@router.get("/permissions")
async def get_permission(
    user_wa_id: str,
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:voice")),
):
    number, provider = await provider_api.project_number(db, tenant.project, business_number)
    return await provider.get_call_permission(number, user_wa_id)


@router.post("/permission-request")
async def permission_request(
    request: VoicePermissionRequest,
    business_number: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_scope("internal:voice")),
):
    number, provider = await provider_api.project_number(db, tenant.project, business_number)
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
    tenant: TenantContext = Depends(require_scope("internal:voice")),
):
    return await provider_api.call_action(db, tenant.project, request, business_number)


@router.post("/transcribe")
async def transcribe(request: VoiceTranscribeRequest, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_scope("internal:voice"))):
    return await voice_api.transcribe(tenant.project, request, db, background_tasks)


@router.post("/synthesize")
async def synthesize(request: VoiceSynthesizeRequest, db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_scope("internal:voice"))):
    return await voice_api.synthesize(tenant.project, request, db)


@router.post("/send")
async def send(request: VoiceSendRequest, db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_scope("internal:voice"))):
    return await voice_api.send(tenant.project, request, db)


@router.get("/voices")
async def voices(tenant: TenantContext = Depends(require_scope("internal:voice"))):
    return {"voices": [{"language": code, "provider": "configured"} for code in __import__("app.core.config", fromlist=["settings"]).settings.voice_language_codes]}


@router.get("/jobs/{job_id}")
async def job(job_id: int, db: AsyncSession = Depends(get_db), tenant: TenantContext = Depends(require_scope("internal:voice"))):
    return await voice_api.get_job(db, tenant.project, job_id)
