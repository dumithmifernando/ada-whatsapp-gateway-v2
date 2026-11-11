from fastapi import APIRouter, Depends, File, UploadFile, HTTPException
from app.core.security import require_admin_key
from app.core.config import settings
from app.services.ada_client import ada_client
from app.providers.ada import AdaProvider
from app.providers.factory import get_provider
from types import SimpleNamespace

router = APIRouter(prefix="/api/admin/ada", tags=["Admin"], dependencies=[Depends(require_admin_key)])


def _provider():
    number = SimpleNamespace(business_number=settings.ada_sender_number, provider="ada")
    provider = get_provider(number)
    if isinstance(provider, AdaProvider):
        provider.client = ada_client
    return number, provider


@router.get("/waba-ids")
async def waba_ids():
    _, provider = _provider()
    return await provider.get_waba_ids()


@router.post("/media")
async def upload_media(file: UploadFile = File(...)):
    _, provider = _provider()
    return await provider.upload_media(file.filename or "upload", await file.read(), file.content_type)


@router.post("/templates")
async def create_template(payload: dict):
    number, provider = _provider()
    return await provider.create_template(number, payload)


@router.get("/templates")
async def list_templates(page_no: int = 1):
    number, provider = _provider()
    return await provider.list_templates(number, page_no=page_no)


@router.delete("/templates/{template_id}")
async def delete_template(template_id: str):
    number, provider = _provider()
    return await provider.delete_template(number, template_id)
