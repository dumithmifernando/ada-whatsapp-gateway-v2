from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Project, Reseller, UsageEvent


def month_start() -> datetime:
    now = datetime.now(timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).replace(tzinfo=None)


async def billable_monthly_usage(db: AsyncSession, reseller_id: int) -> int:
    result = await db.execute(
        select(func.coalesce(func.sum(UsageEvent.units), 0)).where(
            UsageEvent.reseller_id == reseller_id,
            UsageEvent.unit_type == "message",
            UsageEvent.created_at >= month_start(),
        )
    )
    return int(result.scalar_one())


async def enforce_reseller_quota(
    db: AsyncSession,
    project: Project,
    units: int = 1,
) -> None:
    if project.tenant_type != "reseller" or project.api_key_reseller_id is None:
        return
    reseller = (
        await db.execute(select(Reseller).where(Reseller.id == project.api_key_reseller_id))
    ).scalar_one_or_none()
    if reseller is None:
        raise HTTPException(status_code=403, detail="Reseller account is not configured")
    used = await billable_monthly_usage(db, reseller.id)
    if reseller.monthly_quota > 0 and used + units > reseller.monthly_quota:
        raise HTTPException(
            status_code=429,
            detail={
                "code": "MONTHLY_QUOTA_EXCEEDED",
                "message": "The reseller monthly message quota has been exceeded",
                "monthly_quota": reseller.monthly_quota,
                "used": used,
                "requested": units,
            },
        )


async def record_usage(
    db: AsyncSession,
    project: Project,
    *,
    channel_type: str,
    units: int,
    unit_type: str,
) -> UsageEvent:
    row = UsageEvent(
        tenant_type=project.tenant_type,
        tenant_id=project.id,
        reseller_id=project.api_key_reseller_id,
        channel_type=channel_type,
        units=units,
        unit_type=unit_type,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row
