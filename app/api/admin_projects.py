import json
import secrets
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.core.security import require_admin_key
from app.core.key_hashing import hash_api_key
from app.core.encryption import encrypt
from app.core.config import settings
from app.db.session import get_db
from app.models.entities import Project, WhatsAppNumber, ProjectNumberBinding
from app.models.schemas import (
    BindingCreate,
    BindingUpdate,
    NumberCreate,
    NumberUpdate,
    ProjectCreate,
    ProjectUpdate,
    CompanyOnboard,
)
from app.services.project_registry import keywords
from app.services.registry_service import check_project_health, validate_project_url

router = APIRouter(
    prefix="/api/admin",
    tags=["Admin"],
    dependencies=[Depends(require_admin_key)],
)


def _validate_number_provider(data: dict, existing: WhatsAppNumber | None = None) -> None:
    provider = data.get("provider", existing.provider if existing else "ada")
    if provider not in {"ada", "sprout"}:
        raise HTTPException(status_code=422, detail="provider must be ada or sprout")
    if provider == "sprout":
        phone_number_id = data.get("phone_number_id", existing.phone_number_id if existing else None)
        waba_id = data.get("waba_id", existing.waba_id if existing else None)
        provider_key = data.get("provider_key")
        if existing and provider_key is None and existing.provider_key_enc:
            provider_key = "configured"
        if not phone_number_id or not waba_id or not provider_key:
            raise HTTPException(
                status_code=422,
                detail="Sprout numbers require phone_number_id, waba_id, and provider_key",
            )


@router.post("/onboard")
async def onboard_company(req: CompanyOnboard, db: AsyncSession = Depends(get_db)):
    try:
        validate_project_url(req.agent_url, req.incoming_path)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))

    existing_project = (
        await db.execute(select(Project).where(Project.code == req.code))
    ).scalar_one_or_none()
    if existing_project:
        raise HTTPException(status_code=409, detail="Project code already exists")

    number = (
        await db.execute(
            select(WhatsAppNumber).where(
                WhatsAppNumber.business_number == req.business_number
            )
        )
    ).scalar_one_or_none()
    existing_binding = None
    if number:
        existing_binding = (
            await db.execute(
                select(ProjectNumberBinding).where(
                    ProjectNumberBinding.whatsapp_number_id == number.id,
                    ProjectNumberBinding.enabled.is_(True),
                )
            )
        ).scalar_one_or_none()
    if existing_binding:
        raise HTTPException(
            status_code=409,
            detail="WhatsApp number is already bound to an enabled project",
        )
    if not number:
        number = WhatsAppNumber(
            business_number=req.business_number,
            display_name=req.display_name,
            enabled=req.enabled,
        )
        db.add(number)
        await db.flush()

    api_key = secrets.token_urlsafe(32)
    gateway_secret = secrets.token_urlsafe(32)
    project = Project(
        code=req.code,
        name=req.name,
        base_url=req.agent_url,
        incoming_path=req.incoming_path,
        api_key_hash=hash_api_key(api_key),
        gateway_secret=gateway_secret,
        enabled=req.enabled,
    )
    db.add(project)
    await db.flush()
    db.add(
        ProjectNumberBinding(
            project_id=project.id,
            whatsapp_number_id=number.id,
            menu_label=req.name,
            enabled=req.enabled,
        )
    )
    await db.commit()
    await db.refresh(project)
    return {
        "project": {
            "id": project.id,
            "code": project.code,
            "name": project.name,
            "agent_url": project.base_url + project.incoming_path,
            "enabled": project.enabled,
        },
        "number": {
            "business_number": number.business_number,
            "enabled": number.enabled,
            "provider": number.provider,
        },
        "api_key": api_key,
        "gateway_secret": gateway_secret,
        "message": "Store api_key and gateway_secret now; they will not be returned again.",
    }


@router.post("/projects")
async def create_project(req: ProjectCreate, db: AsyncSession = Depends(get_db)):
    try:
        validate_project_url(req.base_url, req.incoming_path)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    existing = (await db.execute(select(Project).where(Project.code == req.code))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Project code already exists")
    values = req.model_dump()
    api_key = values.pop("api_key")
    gateway_secret = values.pop("gateway_secret") or secrets.token_urlsafe(32)
    values["api_key"] = None
    values["api_key_hash"] = hash_api_key(api_key) if api_key else None
    values["gateway_secret"] = gateway_secret
    row = Project(**values)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "enabled": row.enabled,
        "archived_at": row.archived_at,
    }


@router.get("/projects")
async def list_projects(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Project).order_by(Project.code))).scalars().all()
    return [
        {
            "id": p.id, "code": p.code, "name": p.name, "base_url": p.base_url,
            "incoming_path": p.incoming_path, "enabled": p.enabled,
            "archived_at": p.archived_at,
        }
        for p in rows
    ]


@router.get("/projects/{code}")
async def get_project(code: str, db: AsyncSession = Depends(get_db)):
    p = (await db.execute(select(Project).where(Project.code == code))).scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    return {
        "id": p.id, "code": p.code, "name": p.name, "base_url": p.base_url,
        "incoming_path": p.incoming_path, "enabled": p.enabled,
        "archived_at": p.archived_at,
    }


@router.patch("/projects/{code}")
async def update_project(code: str, req: ProjectUpdate, db: AsyncSession = Depends(get_db)):
    p = (await db.execute(select(Project).where(Project.code == code))).scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    values = req.model_dump(exclude_unset=True)
    try:
        validate_project_url(
            values.get("base_url", p.base_url),
            values.get("incoming_path", p.incoming_path),
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    if "api_key" in values:
        api_key = values.pop("api_key")
        p.api_key = None
        p.api_key_hash = hash_api_key(api_key) if api_key else None
        if "gateway_secret" not in values:
            p.gateway_secret = secrets.token_urlsafe(32)
    if "gateway_secret" in values:
        p.gateway_secret = values.pop("gateway_secret")
    for k, v in values.items():
        setattr(p, k, v)
    await db.commit()
    return {"ok": True, "code": p.code, "enabled": p.enabled, "archived_at": p.archived_at}


@router.post("/projects/{code}/rotate-key")
async def rotate_project_key(code: str, db: AsyncSession = Depends(get_db)):
    p = (await db.execute(select(Project).where(Project.code == code))).scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    new_key = secrets.token_urlsafe(32)
    new_gateway_secret = secrets.token_urlsafe(32)
    p.api_key = None
    p.api_key_hash = hash_api_key(new_key)
    p.gateway_secret = new_gateway_secret
    await db.commit()
    return {
        "code": p.code,
        "api_key": new_key,
        "gateway_secret": new_gateway_secret,
        "message": "Store this key now; it will not be returned again.",
    }


@router.delete("/projects/{code}")
async def disable_project(code: str, db: AsyncSession = Depends(get_db)):
    p = (await db.execute(select(Project).where(Project.code == code))).scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    p.enabled = False
    await db.commit()
    return {"ok": True, "code": code, "enabled": False}


@router.post("/projects/{code}/archive")
async def archive_project(code: str, db: AsyncSession = Depends(get_db)):
    p = (await db.execute(select(Project).where(Project.code == code))).scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    p.enabled = False
    p.archived_at = p.archived_at or datetime.now(timezone.utc)
    await db.commit()
    return {"ok": True, "code": code, "enabled": p.enabled, "archived_at": p.archived_at}


@router.post("/projects/{code}/restore")
async def restore_project(code: str, db: AsyncSession = Depends(get_db)):
    p = (await db.execute(select(Project).where(Project.code == code))).scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    p.enabled = True
    p.archived_at = None
    await db.commit()
    return {"ok": True, "code": code, "enabled": p.enabled, "archived_at": p.archived_at}


@router.post("/projects/{code}/validate-url")
async def validate_url(code: str, db: AsyncSession = Depends(get_db)):
    p = (await db.execute(select(Project).where(Project.code == code))).scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        target_url = validate_project_url(p.base_url, p.incoming_path)
    except ValueError as error:
        return {"valid": False, "code": code, "error": str(error)}
    return {"valid": True, "code": code, "target_url": target_url}


@router.get("/projects/{code}/health")
async def project_health(code: str, db: AsyncSession = Depends(get_db)):
    p = (await db.execute(select(Project).where(Project.code == code))).scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        return {"code": code, **await check_project_health(p)}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@router.post("/numbers")
async def create_number(req: NumberCreate, db: AsyncSession = Depends(get_db)):
    existing = (await db.execute(
        select(WhatsAppNumber).where(WhatsAppNumber.business_number == req.business_number)
    )).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="WhatsApp number already exists")
    values = req.model_dump(exclude={"provider_key", "webhook_secret"})
    _validate_number_provider(req.model_dump(), None)
    if req.provider_key:
        values["provider_key_enc"] = encrypt(req.provider_key)
    if req.webhook_secret:
        values["webhook_secret_enc"] = encrypt(req.webhook_secret)
    row = WhatsAppNumber(**values)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {
        "id": row.id,
        "business_number": row.business_number,
        "enabled": row.enabled,
        "provider": row.provider,
    }


@router.patch("/numbers/{business_number}")
async def update_number(
    business_number: str,
    req: NumberUpdate,
    db: AsyncSession = Depends(get_db),
):
    row = (await db.execute(
        select(WhatsAppNumber).where(WhatsAppNumber.business_number == business_number)
    )).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="WhatsApp number not found")
    values = req.model_dump(exclude_unset=True)
    _validate_number_provider(values, row)
    provider_key = values.pop("provider_key", None)
    webhook_secret = values.pop("webhook_secret", None)
    for key, value in values.items():
        setattr(row, key, value)
    if provider_key is not None:
        row.provider_key_enc = encrypt(provider_key)
    if webhook_secret is not None:
        row.webhook_secret_enc = encrypt(webhook_secret)
    await db.commit()
    return {"ok": True, "business_number": row.business_number, "enabled": row.enabled}


@router.get("/numbers/{number_id}/sprout-webhook")
async def sprout_webhook_url(number_id: int, db: AsyncSession = Depends(get_db)):
    row = await db.get(WhatsAppNumber, number_id)
    if row is None:
        raise HTTPException(status_code=404, detail="WhatsApp number not found")
    return {
        "number_id": number_id,
        "webhook_url": f"{(settings.public_base_url or '').rstrip('/')}/webhooks/sprout/{number_id}",
        "path": f"/webhooks/sprout/{number_id}",
        "message": "Register this URL with Sprout over HTTPS.",
    }


@router.get("/numbers")
async def list_numbers(db: AsyncSession = Depends(get_db)):
    q = await db.execute(
        select(WhatsAppNumber)
        .options(selectinload(WhatsAppNumber.bindings).selectinload(ProjectNumberBinding.project))
        .order_by(WhatsAppNumber.business_number)
    )
    rows = q.scalars().all()
    return [
        {
            "business_number": n.business_number,
            "display_name": n.display_name,
            "enabled": n.enabled,
            "provider": n.provider,
            "phone_number_id": n.phone_number_id,
            "waba_id": n.waba_id,
            "projects": [
                {
                    "code": b.project.code,
                    "menu_label": b.menu_label,
                    "enabled": b.enabled,
                    "project_enabled": b.project.enabled,
                    "archived_at": b.project.archived_at,
                }
                for b in n.bindings if b.project
            ],
        }
        for n in rows
    ]


@router.post("/bindings")
async def create_binding(req: BindingCreate, db: AsyncSession = Depends(get_db)):
    p = (await db.execute(select(Project).where(Project.code == req.project_code))).scalar_one_or_none()
    n = (await db.execute(
        select(WhatsAppNumber).where(WhatsAppNumber.business_number == req.business_number)
    )).scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    if not p.enabled or p.archived_at:
        raise HTTPException(status_code=409, detail="Cannot bind a disabled or archived project")
    if not n:
        raise HTTPException(status_code=404, detail="WhatsApp number not found")

    existing = (await db.execute(
        select(ProjectNumberBinding).where(
            ProjectNumberBinding.project_id == p.id,
            ProjectNumberBinding.whatsapp_number_id == n.id,
        )
    )).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Binding already exists")

    row = ProjectNumberBinding(
        project_id=p.id,
        whatsapp_number_id=n.id,
        menu_label=req.menu_label,
        menu_description=req.menu_description,
        route_keywords_json=json.dumps(req.route_keywords),
        menu_order=req.menu_order,
        enabled=req.enabled,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {"id": row.id, "project_code": p.code, "business_number": n.business_number}


@router.get("/bindings")
async def list_bindings(
    project_code: str | None = None,
    business_number: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    query = select(ProjectNumberBinding).options(
        selectinload(ProjectNumberBinding.project),
        selectinload(ProjectNumberBinding.whatsapp_number),
    )
    if project_code:
        query = query.join(ProjectNumberBinding.project).where(Project.code == project_code)
    if business_number:
        query = query.join(ProjectNumberBinding.whatsapp_number).where(
            WhatsAppNumber.business_number == business_number
        )
    rows = (await db.execute(query.order_by(ProjectNumberBinding.menu_order))).scalars().all()
    return [
        {
            "id": b.id,
            "project_code": b.project.code,
            "business_number": b.whatsapp_number.business_number,
            "menu_label": b.menu_label,
            "menu_description": b.menu_description,
            "route_keywords": keywords(b),
            "menu_order": b.menu_order,
            "enabled": b.enabled,
        }
        for b in rows
    ]


@router.patch("/bindings/{binding_id}")
async def update_binding(
    binding_id: int,
    req: BindingUpdate,
    db: AsyncSession = Depends(get_db),
):
    binding = (await db.execute(
        select(ProjectNumberBinding).where(ProjectNumberBinding.id == binding_id)
    )).scalar_one_or_none()
    if not binding:
        raise HTTPException(status_code=404, detail="Binding not found")
    values = req.model_dump(exclude_unset=True)
    if "route_keywords" in values:
        binding.route_keywords_json = json.dumps(values.pop("route_keywords"))
    for key, value in values.items():
        setattr(binding, key, value)
    await db.commit()
    return {
        "ok": True,
        "binding_id": binding.id,
        "enabled": binding.enabled,
        "menu_label": binding.menu_label,
    }


@router.delete("/bindings/{binding_id}")
async def delete_binding(binding_id: int, db: AsyncSession = Depends(get_db)):
    b = (await db.execute(
        select(ProjectNumberBinding).where(ProjectNumberBinding.id == binding_id)
    )).scalar_one_or_none()
    if not b:
        raise HTTPException(status_code=404, detail="Binding not found")
    await db.delete(b)
    await db.commit()
    return {"ok": True, "binding_id": binding_id}
