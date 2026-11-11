import json
import logging
import re
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import HTTPException
from app.models.entities import Project, WhatsAppNumber, ProjectNumberBinding


logger = logging.getLogger(__name__)


def _mask_phone(value: str) -> str:
    if len(value) <= 4:
        return "***"
    return f"{value[:2]}***{value[-2:]}"


async def get_project(db: AsyncSession, code: str) -> Project | None:
    q = await db.execute(select(Project).where(Project.code == code))
    return q.scalar_one_or_none()


async def get_number(db: AsyncSession, business_number: str) -> WhatsAppNumber | None:
    q = await db.execute(
        select(WhatsAppNumber)
        .options(selectinload(WhatsAppNumber.bindings).selectinload(ProjectNumberBinding.project))
        .where(WhatsAppNumber.business_number == business_number, WhatsAppNumber.enabled.is_(True))
    )
    return q.scalar_one_or_none()


async def enabled_bindings_for_number(db: AsyncSession, business_number: str):
    number = await get_number(db, business_number)
    if not number:
        return []

    bindings = [
        b for b in number.bindings
        if b.enabled and b.project and b.project.enabled and b.project.archived_at is None
    ]
    return sorted(bindings, key=lambda x: (x.menu_order, x.project.code))


async def resolve_sender_for_project(
    db: AsyncSession,
    project: Project,
    requested_from_number: str | None = None,
) -> str:
    q = await db.execute(
        select(ProjectNumberBinding)
        .options(selectinload(ProjectNumberBinding.whatsapp_number))
        .where(
            ProjectNumberBinding.project_id == project.id,
            ProjectNumberBinding.enabled.is_(True),
        )
    )
    bindings = [
        b for b in q.scalars().all()
        if b.whatsapp_number and b.whatsapp_number.enabled
    ]

    if requested_from_number:
        for b in bindings:
            if b.whatsapp_number.business_number == requested_from_number:
                return requested_from_number
        logger.warning(
            "Project %s attempted to send from an unbound WhatsApp number %s",
            project.code,
            _mask_phone(requested_from_number),
        )
        raise HTTPException(status_code=403, detail="Project is not bound to requested WhatsApp number")

    if len(bindings) == 1:
        return bindings[0].whatsapp_number.business_number

    if not bindings:
        raise HTTPException(status_code=400, detail="Project has no enabled WhatsApp number binding")

    raise HTTPException(
        status_code=400,
        detail="Project has multiple WhatsApp numbers; from_number is required",
    )


def keywords(binding: ProjectNumberBinding) -> list[str]:
    try:
        values = json.loads(binding.route_keywords_json or "[]")
        return [str(v).strip() for v in values if str(v).strip()]
    except Exception:
        return []


def normalize_routing_text(value: str) -> str:
    return re.sub(r"[^\w]+", " ", value.casefold(), flags=re.UNICODE).strip()


def binding_match_score(binding: ProjectNumberBinding, incoming_text: str) -> int:
    normalized_text = normalize_routing_text(incoming_text)
    if not normalized_text:
        return 0

    candidates = [binding.menu_label, binding.project.code, *keywords(binding)]
    best_score = 0
    for candidate in candidates:
        normalized_candidate = normalize_routing_text(candidate)
        if not normalized_candidate:
            continue
        if normalized_text == normalized_candidate:
            score = 1000 + len(normalized_candidate)
        elif re.search(
            rf"(?<!\w){re.escape(normalized_candidate)}(?!\w)",
            normalized_text,
            flags=re.UNICODE,
        ):
            score = 500 + len(normalized_candidate)
        else:
            continue
        best_score = max(best_score, score)
    return best_score
