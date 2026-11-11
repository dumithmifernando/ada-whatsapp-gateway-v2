from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import require_admin_key
from app.db.session import get_db
from app.models.schemas import SessionActivate, SessionEnd
from app.services.session_manager import activate_session, end_session, get_active_session

router = APIRouter(
    prefix="/api/admin/sessions",
    tags=["Admin"],
    dependencies=[Depends(require_admin_key)],
)


@router.post("/activate")
async def activate(req: SessionActivate, db: AsyncSession = Depends(get_db)):
    try:
        s = await activate_session(
            db, req.business_number, req.customer_number, req.project_code,
            req.ttl_minutes, req.context
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {
        "id": s.id,
        "business_number": s.business_number,
        "customer_number": s.customer_number,
        "active_project_code": s.active_project_code,
        "expires_at": s.expires_at.isoformat(),
    }


@router.post("/end")
async def end(req: SessionEnd, db: AsyncSession = Depends(get_db)):
    count = await end_session(db, req.business_number, req.customer_number)
    return {"ok": True, "closed_sessions": count}


@router.get("/active")
async def active(business_number: str, customer_number: str, db: AsyncSession = Depends(get_db)):
    s = await get_active_session(db, business_number, customer_number)
    if not s:
        return {"active": False}
    return {
        "active": True,
        "project_code": s.active_project_code,
        "expires_at": s.expires_at.isoformat(),
        "last_activity_at": s.last_activity_at.isoformat(),
    }
