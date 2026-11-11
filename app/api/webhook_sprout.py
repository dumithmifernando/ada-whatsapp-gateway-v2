import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import decrypt
from app.db.session import get_db
from app.models.entities import WhatsAppNumber
from app.services.sprout_webhook import process_sprout_payload, verify_signature

logger = logging.getLogger(__name__)
router = APIRouter(tags=["webhook"])


@router.post("/webhooks/sprout/{number_id}")
async def sprout_webhook(
    number_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    x_sprout_signature_256: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    body = await request.body()
    number = await db.get(WhatsAppNumber, number_id)
    try:
        secret = decrypt(number.webhook_secret_enc) if number and number.webhook_secret_enc else None
    except (RuntimeError, ValueError):
        secret = None
        x_sprout_signature_256 = "__invalid_secret__"
    if number is None or not verify_signature(body, x_sprout_signature_256, secret):
        return JSONResponse(
            status_code=401,
            content={"detail": "Invalid Sprout webhook signature"},
        )
    try:
        payload = json.loads(body)
    except ValueError:
        return JSONResponse(
            status_code=400,
            content={"detail": "Request body must be valid JSON"},
        )
    if not isinstance(payload, dict):
        return JSONResponse(
            status_code=400,
            content={"detail": "Request body must be a JSON object"},
        )
    background_tasks.add_task(process_sprout_payload, number_id, payload)
    return {"ok": True}
