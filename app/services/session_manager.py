import json
import logging
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.models.entities import ConversationSession, Project, ProjectNumberBinding, WhatsAppNumber

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _mask_phone(value: str) -> str:
    if len(value) <= 4:
        return "***"
    return f"{value[:2]}***{value[-2:]}"


async def get_active_session(
    db: AsyncSession,
    business_number: str,
    customer_number: str,
) -> ConversationSession | None:
    now = _utc_now()
    q = await db.execute(
        select(ConversationSession)
        .where(
            ConversationSession.business_number == business_number,
            ConversationSession.customer_number == customer_number,
            ConversationSession.status == "active",
        )
        .order_by(ConversationSession.id.desc())
    )
    session = q.scalars().first()
    if not session:
        return None

    if session.expires_at <= now:
        session.status = "expired"
        await db.commit()
        logger.info(
            "Expired session for business=%s customer=%s",
            _mask_phone(business_number),
            _mask_phone(customer_number),
        )
        return None

    await db.commit()
    return session


async def refresh_session(db: AsyncSession, session: ConversationSession) -> ConversationSession:
    now = _utc_now()
    session.last_activity_at = now
    session.expires_at = now + timedelta(minutes=settings.default_session_ttl_minutes)
    await db.commit()
    return session


async def activate_session(
    db: AsyncSession,
    business_number: str,
    customer_number: str,
    project_code: str,
    ttl_minutes: int | None = None,
    context: dict | None = None,
):
    # Ensure project exists and enabled.
    q = await db.execute(
        select(Project).where(Project.code == project_code, Project.enabled.is_(True))
    )
    project = q.scalar_one_or_none()
    if not project:
        raise ValueError("Project not found or disabled")

    q = await db.execute(
        select(ProjectNumberBinding)
        .join(ProjectNumberBinding.whatsapp_number)
        .where(
            ProjectNumberBinding.project_id == project.id,
            ProjectNumberBinding.enabled.is_(True),
            WhatsAppNumber.business_number == business_number,
            WhatsAppNumber.enabled.is_(True),
        )
    )
    if q.scalar_one_or_none() is None:
        raise ValueError("Project is not enabled for this WhatsApp number")

    # Close any active sessions for the same WhatsApp customer+business-number pair.
    q = await db.execute(
        select(ConversationSession).where(
            ConversationSession.business_number == business_number,
            ConversationSession.customer_number == customer_number,
            ConversationSession.status == "active",
        )
    )
    for row in q.scalars().all():
        row.status = "closed"

    now = _utc_now()
    ttl = ttl_minutes or settings.default_session_ttl_minutes
    session = ConversationSession(
        business_number=business_number,
        customer_number=customer_number,
        active_project_code=project_code,
        status="active",
        context_json=json.dumps(context or {}, ensure_ascii=False),
        created_at=now,
        last_activity_at=now,
        expires_at=now + timedelta(minutes=ttl),
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


async def end_session(
    db: AsyncSession,
    business_number: str,
    customer_number: str,
):
    q = await db.execute(
        select(ConversationSession).where(
            ConversationSession.business_number == business_number,
            ConversationSession.customer_number == customer_number,
            ConversationSession.status == "active",
        )
    )
    rows = q.scalars().all()
    for row in rows:
        row.status = "closed"
    await db.commit()
    if rows:
        logger.info(
            "Closed session for business=%s customer=%s",
            _mask_phone(business_number),
            _mask_phone(customer_number),
        )
    return len(rows)
