import asyncio
from datetime import datetime, timezone

import httpx
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Project
from app.services.dead_letter import record_dead_letter


MAX_FORWARD_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 0.1
RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}


def normalize_ada_payload(payload: dict, project: Project) -> dict:
    if payload.get("sprout_event_type"):
        peer = payload.get("peer_wa_id") or payload.get("peer_user_id")
        event_type = payload["sprout_event_type"]
        event_id = str(payload.get("sprout_event_id") or "")
        return {
            "channel": "whatsapp",
            "project_id": project.id,
            "project_code": project.code,
            "project_name": project.name,
            "company_name": project.name,
            "event_type": event_type,
            "business_number": payload.get("accountNo"),
            "business_name": payload.get("accountName"),
            "customer_number": peer,
            "sender_phone": peer,
            "conversation_key": f"{project.id}:{peer}",
            "customer_name": payload.get("fromName"),
            "message_id": event_id,
            "idempotency_key": event_id,
            "timestamp": payload.get("timestamp") or datetime.now(timezone.utc).isoformat(),
            "message_type": event_type,
            "text": payload.get("text"),
            "media_url": None,
            "media_mime": None,
            "file_name": None,
            "location": None,
            "contact_attached": None,
            "raw": payload.get("raw", payload),
        }
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    raw_media_mime = payload.get("mediaMIME") or data.get("mediaMIME")
    media_mime = str(raw_media_mime).split(";", 1)[0].strip().lower() if raw_media_mime else None
    message_type = payload.get("type") or data.get("type")
    if str(message_type).casefold() == "audio":
        message_type = "voice"
    if media_mime and media_mime.startswith("audio/"):
        message_type = "voice"
    elif media_mime:
        if media_mime.startswith("image/"):
            message_type = "image"
        elif media_mime.startswith("video/"):
            message_type = "video"
        elif media_mime.startswith(("audio/", "voice/")):
            message_type = "voice"
        elif message_type == "document":
            message_type = "document"
    message_id = data.get("id")
    customer_number = payload.get("fromNo") or data.get("custNo")
    timestamp = (
        payload.get("timestamp")
        or data.get("timestamp")
        or payload.get("messageTimestamp")
        or datetime.now(timezone.utc).isoformat()
    )
    normalized = {
        "channel": "whatsapp",
        "project_id": project.id,
        "project_code": project.code,
        "project_name": project.name,
        "company_name": project.name,
        "event_type": payload.get("eventType"),
        "business_number": payload.get("accountNo"),
        "business_name": payload.get("accountName"),
        "customer_number": customer_number,
        "sender_phone": customer_number,
        "conversation_key": f"{project.id}:{customer_number}",
        "customer_name": payload.get("fromName") or data.get("custName"),
        "message_id": message_id,
        "idempotency_key": message_id,
        "timestamp": timestamp,
        "message_type": message_type,
        "text": payload.get("text") or data.get("text"),
        "media_url": payload.get("mediaURL") or data.get("mediaURL"),
        "media_mime": media_mime,
        "file_name": payload.get("fileName") or data.get("fileName"),
        "location": payload.get("locationDetails") or data.get("locationDetails"),
        "contact_attached": payload.get("contactAttached") or data.get("contactAttached"),
        "raw": payload,
    }
    if payload.get("input_type") == "voice" or payload.get("transcript") is not None:
        normalized.update(
            {
                "input_type": "voice",
                "transcript": payload.get("transcript"),
                "transcript_language": payload.get("transcript_language"),
            }
        )
    return normalized


async def forward_to_project(
    db: AsyncSession,
    project: Project,
    payload: dict,
    *,
    max_attempts: int = MAX_FORWARD_ATTEMPTS,
    timeout_seconds: float = 20,
    record_failure: bool = True,
):
    target = project.base_url.rstrip("/") + project.incoming_path
    normalized = normalize_ada_payload(payload, project)
    headers = {"X-Gateway-Project": project.code}
    if project.gateway_secret:
        headers["X-Gateway-Secret"] = project.gateway_secret
    if normalized["message_id"]:
        headers["Idempotency-Key"] = str(normalized["message_id"])

    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        last_error: str | None = None
        attempts = 0
        for attempts in range(1, max_attempts + 1):
            try:
                response = await client.post(target, json=normalized, headers=headers)
                response.raise_for_status()
                return {
                    "routed": True,
                    "project_code": project.code,
                    "target": target,
                    "target_status": response.status_code,
                    "target_response": response.text[:1000],
                }
            except httpx.HTTPStatusError as error:
                response = error.response
                last_error = f"HTTP {response.status_code}: {response.text[:1000]}"
                should_retry = response.status_code in RETRYABLE_STATUS_CODES
            except httpx.RequestError as error:
                last_error = f"{type(error).__name__}: {error}"
                should_retry = True

            if attempts >= max_attempts or not should_retry:
                break
            await asyncio.sleep(RETRY_DELAY_SECONDS * attempts)

    if record_failure:
        await record_dead_letter(
            db,
            project_code=project.code,
            target_url=target,
            business_number=payload.get("accountNo"),
            customer_number=payload.get("fromNo"),
            ada_message_id=(payload.get("data") or {}).get("id") if isinstance(payload.get("data"), dict) else None,
            attempts=attempts,
            error=last_error or "Unknown downstream forwarding failure",
            payload=payload,
        )
    raise HTTPException(
        status_code=502,
        detail={
            "message": "Downstream project forwarding failed",
            "project_code": project.code,
            "target": target,
            "attempts": attempts,
            "error": last_error,
        },
    )
