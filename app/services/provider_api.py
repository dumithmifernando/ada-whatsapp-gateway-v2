from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import (
    CallSession,
    Project,
    ProjectNumberBinding,
    WhatsAppNumber,
)
from app.providers.ada import AdaProvider
from app.providers.factory import get_provider
from app.providers.exceptions import NotSupportedByProvider
from app.services.project_registry import resolve_sender_for_project


async def project_number(
    db: AsyncSession,
    project: Project,
    requested: str | None = None,
) -> tuple[WhatsAppNumber, Any]:
    sender = await resolve_sender_for_project(db, project, requested)
    number = (
        await db.execute(
            select(WhatsAppNumber).where(
                WhatsAppNumber.business_number == sender,
                WhatsAppNumber.enabled.is_(True),
            )
        )
    ).scalar_one_or_none()
    if number is None:
        raise HTTPException(status_code=404, detail="WhatsApp number not found")
    provider = get_provider(number)
    if isinstance(provider, AdaProvider):
        from app.services import text_api

        provider.client = text_api.ada_client
    return number, provider


async def list_templates(db: AsyncSession, project: Project, query: dict, number: str | None = None):
    row, provider = await project_number(db, project, number)
    return await provider.list_templates(row, **query)


async def create_template(db: AsyncSession, project: Project, body: dict, number: str | None = None):
    row, provider = await project_number(db, project, number)
    return await provider.create_template(row, body)


async def edit_template(
    db: AsyncSession,
    project: Project,
    template_id: str,
    body: dict,
    number: str | None = None,
):
    row, provider = await project_number(db, project, number)
    return await provider.edit_template(row, template_id, body)


async def delete_template(
    db: AsyncSession,
    project: Project,
    template_id: str,
    name: str | None = None,
    number: str | None = None,
):
    row, provider = await project_number(db, project, number)
    return await provider.delete_template(row, template_id, name)


def _call_body(request: Any, project: Project) -> dict:
    body = request.model_dump(exclude_none=True)
    body["action"] = request.action
    body.pop("call_id", None)
    if request.action == "connect":
        body["to"] = request.to
        body["session"] = request.session
    elif request.action in {"pre_accept", "accept"}:
        body["call_id"] = request.call_id
        body["answer"] = request.answer
    else:
        body["call_id"] = request.call_id
    body["biz_opaque_callback_data"] = (
        request.biz_opaque_callback_data or project.code
    )[:512]
    return body


def validate_call_request(request: Any) -> None:
    if request.action == "connect":
        session = request.session or {}
        if not request.to:
            raise HTTPException(status_code=422, detail="connect requires to")
        if session.get("sdp_type") != "offer" or not session.get("sdp"):
            raise HTTPException(
                status_code=422,
                detail="connect requires session.sdp_type=offer and session.sdp",
            )
    elif request.action in {"pre_accept", "accept"}:
        answer_sdp = (
            request.answer.get("sdp")
            if isinstance(request.answer, dict)
            else request.answer
        )
        if not request.call_id or not answer_sdp:
            raise HTTPException(
                status_code=422,
                detail=f"{request.action} requires call_id and answer.sdp",
            )
    elif not request.call_id:
        raise HTTPException(status_code=422, detail=f"{request.action} requires call_id")


async def call_action(
    db: AsyncSession,
    project: Project,
    request: Any,
    number: str | None = None,
    reseller_code: str | None = None,
):
    validate_call_request(request)
    row, provider = await project_number(db, project, number)
    body = _call_body(request, project)
    if reseller_code and not request.biz_opaque_callback_data:
        body["biz_opaque_callback_data"] = reseller_code[:512]
    if request.action == "connect":
        permission = await provider.get_call_permission(row, request.to)
        if (
            permission.get("can_perform_action") is False
            or str(permission.get("status", "")).lower() == "no_permission"
        ):
            raise HTTPException(
                status_code=403,
                detail="Call permission is not available for this WhatsApp user",
            )
    result = await provider.call_action(row, body)
    if request.action == "connect":
        call_id = result.get("call_id") or result.get("id")
        if call_id:
            db.add(
                CallSession(
                    call_id=str(call_id),
                    number_id=row.id,
                    project_code=project.code,
                    direction="USER_INITIATED",
                    peer_wa_id=request.to.lstrip("+") if request.to else None,
                    status="CONNECTING",
                    callback_data=body.get("biz_opaque_callback_data"),
                )
            )
            await db.commit()
    return result
