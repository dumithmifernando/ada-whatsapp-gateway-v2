from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import TenantContext, require_any_scope, require_scope
from app.db.session import get_db
from app.models.entities import UsageEvent


router = APIRouter(tags=["usage"])


def _view(row: UsageEvent) -> dict:
    return {
        "id": row.id,
        "tenant_type": row.tenant_type,
        "tenant_id": row.tenant_id,
        "reseller_id": row.reseller_id,
        "channel_type": row.channel_type,
        "units": row.units,
        "unit_type": row.unit_type,
        "created_at": row.created_at.isoformat(),
    }


@router.get("/v1/reseller/usage", tags=["Reseller-Text"])
async def reseller_usage(
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    channel_type: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant: TenantContext = Depends(require_any_scope(["reseller:text", "reseller:voice"])),
):
    query = select(UsageEvent).where(UsageEvent.reseller_id == tenant.reseller.id)
    if start:
        query = query.where(UsageEvent.created_at >= start.astimezone(timezone.utc).replace(tzinfo=None))
    if end:
        query = query.where(UsageEvent.created_at < end.astimezone(timezone.utc).replace(tzinfo=None))
    if channel_type:
        query = query.where(UsageEvent.channel_type == channel_type)
    rows = (await db.execute(query.order_by(UsageEvent.created_at))).scalars().all()
    return [_view(row) for row in rows]


@router.get("/v1/admin/usage", tags=["Admin"])
async def admin_usage(
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    channel_type: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _: TenantContext = Depends(require_scope("admin")),
):
    query = select(UsageEvent)
    if start:
        query = query.where(UsageEvent.created_at >= start.astimezone(timezone.utc).replace(tzinfo=None))
    if end:
        query = query.where(UsageEvent.created_at < end.astimezone(timezone.utc).replace(tzinfo=None))
    if channel_type:
        query = query.where(UsageEvent.channel_type == channel_type)
    rows = (await db.execute(query.order_by(UsageEvent.created_at))).scalars().all()
    return [_view(row) for row in rows]
