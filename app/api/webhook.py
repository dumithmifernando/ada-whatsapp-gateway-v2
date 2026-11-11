import logging
import secrets
from fastapi import APIRouter, BackgroundTasks, Request, Depends, Header, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.db.session import get_db
from app.services.message_logger import log_message, update_status
from app.services.meta_adapter import cloud_api_statuses, cloud_api_to_ada, is_cloud_api_payload
from app.services.router_service import route_incoming
from app.services.voice_pipeline import process_voice_payload


logger = logging.getLogger(__name__)

router = APIRouter(tags=["webhook"])


def _matches(candidate: str | None, expected: str) -> bool:
    """Constant-time comparison on bytes so non-ASCII input returns False instead of raising."""
    if candidate is None:
        return False
    return secrets.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


async def verify_ada_webhook(
    request: Request,
    x_ada_webhook_secret: str | None = Header(default=None),
):
    """Accept the secret from the X-ADA-Webhook-Secret header or the /webhooks/ada/{secret} path.

    The path value is read from request.path_params, so ?secret=... in the query string is NOT accepted.
    Fails closed: if no secret is configured, every request is rejected.
    """
    expected = settings.ada_webhook_secret
    path_secret = request.path_params.get("secret")

    if expected and (_matches(x_ada_webhook_secret, expected) or _matches(path_secret, expected)):
        return

    logger.warning(
        "ADA webhook auth failed: secret_configured=%s header_present=%s path_secret_present=%s",
        bool(expected),
        x_ada_webhook_secret is not None,
        path_secret is not None,
    )
    raise HTTPException(status_code=401, detail="Invalid ADA webhook secret")


async def process_ada_payload(
    payload: dict,
    db: AsyncSession,
    background_tasks: BackgroundTasks | None = None,
) -> dict:
    """Original handler body, unchanged, operating on one ADA-shaped payload."""
    event_type = payload.get("eventType")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}

    if event_type == "MessageStatus":
        msg_id = data.get("id")
        status = data.get("status")
        if msg_id and status:
            status_result = await update_status(db, str(msg_id), str(status), payload)
        else:
            status_result = {
                "processed": False,
                "duplicate": False,
                "matched": False,
                "reason": "MessageStatus requires data.id and data.status",
            }
        return {"ok": True, "event": "MessageStatus", "status": status_result}

    if event_type == "TicketCreated":
        await log_message(db, direction="inbound", payload=payload, message_type="ticket")
        return {"ok": True, "event": event_type}

    if not event_type and payload.get("type") == "TEMPLATE_STATUS":
        await log_message(db, direction="inbound", payload=payload, message_type="template_status")
        return {"ok": True, "event": "TEMPLATE_STATUS"}

    raw_id = data.get("id")
    message_id = str(raw_id) if raw_id is not None else None
    raw_mime = payload.get("mediaMIME") or data.get("mediaMIME") or ""
    is_voice = (
        str(payload.get("type") or data.get("type") or "").casefold() == "voice"
        or str(raw_mime).split(";", 1)[0].casefold().startswith("audio/")
    )
    if is_voice:
        payload["input_type"] = "voice"
    try:
        await log_message(
            db,
            direction="inbound",
            payload=payload,
            business_number=payload.get("accountNo"),
            customer_number=payload.get("fromNo") or data.get("custNo"),
            message_type=payload.get("type") or data.get("type"),
            ada_message_id=message_id,
            status="received",
        )
    except IntegrityError:
        await db.rollback()
        logger.info("Ignored duplicate inbound ADA message id=%s", message_id)
        return {"ok": True, "duplicate": True}

    if is_voice and settings.voice_enabled:
        if background_tasks is not None:
            background_tasks.add_task(process_voice_payload, payload)
            return {"ok": True, "event": event_type, "voice_queued": True}
        await process_voice_payload(payload)
        return {"ok": True, "event": event_type, "voice_processed": True}

    try:
        routing = await route_incoming(db, payload)
    except Exception:
        await db.rollback()
        logger.exception("Inbound ADA message processing failed; acknowledging message")
        return {"ok": True, "processed": False, "reason": "processing_failed"}
    return {"ok": True, "event": event_type, "routing": routing}


@router.post("/webhooks/ada")
@router.post(
    "/webhooks/ada/{secret}",
    include_in_schema=False,
)
async def ada_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    _: None = Depends(verify_ada_webhook),
    db: AsyncSession = Depends(get_db),
):
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="Request body must be valid JSON")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Request body must be a JSON object")

    # Real inbound traffic arrives in WhatsApp Cloud API format; convert to the ADA shape
    # the rest of the gateway understands, then process each message / status separately.
    if is_cloud_api_payload(payload):
        logger.info("Inbound Cloud API-format webhook; converting to ADA shape")
        results = []
        for item in cloud_api_to_ada(payload) + cloud_api_statuses(payload):
            results.append(await process_ada_payload(item, db, background_tasks))
        return {"ok": True, "format": "cloud_api", "results": results}

    return await process_ada_payload(payload, db, background_tasks)