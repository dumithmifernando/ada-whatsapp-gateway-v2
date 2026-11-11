import asyncio
import json
import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.entities import ConversationSession, Project
from app.models.schemas import MediaRequest, MultiMessageItem, MultiMessageRequest, TextRequest
from app.services.ada_client import ada_client
from app.providers.ada import AdaProvider
from app.providers.factory import get_provider
from app.services.project_registry import get_number
from app.services.dead_letter import record_dead_letter
from app.services.message_logger import log_message
from app.services.session_manager import (
    activate_session,
    get_active_session,
    refresh_session,
)


logger = logging.getLogger(__name__)

MAX_AGENT_ATTEMPTS = 3
MAX_WHATSAPP_TEXT_LENGTH = 4000
FALLBACK_TEXT = "Sorry, I couldn't process that. Please try again."


async def _provider_for_business(db: AsyncSession, business_number: str):
    number = await get_number(db, business_number)
    if number is None:
        number = type("ProviderNumber", (), {
            "business_number": business_number,
            "provider": "ada",
        })()
    provider = get_provider(number)
    if isinstance(provider, AdaProvider):
        provider.client = ada_client
    return number, provider


def _agent_headers() -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if settings.agent_slt_corp_api_key:
        headers["Authorization"] = "Bearer " + settings.agent_slt_corp_api_key
    return headers


def _agent_api_url(path: str) -> str:
    return settings.agent_slt_corp_api_base_url.rstrip("/") + path


def _message_id(payload: dict) -> str | None:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    value = data.get("id") or payload.get("messageId")
    return str(value) if value is not None else None


def _message_type(payload: dict) -> str:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    return str(payload.get("type") or data.get("type") or "message")


def _session_context(session: ConversationSession | None) -> dict:
    if not session:
        return {}
    try:
        value = json.loads(session.context_json or "{}")
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _split_text(value: str) -> list[str]:
    return [
        value[index : index + MAX_WHATSAPP_TEXT_LENGTH]
        for index in range(0, len(value), MAX_WHATSAPP_TEXT_LENGTH)
    ] or [FALLBACK_TEXT]


def _agent_message(normalized: dict) -> str:
    text = (normalized.get("text") or "").strip()
    if text:
        return text
    message_type = normalized.get("message_type") or "message"
    return f"I received your {message_type} message. Please send it as text so I can help."


async def _ensure_session(
    db: AsyncSession,
    project: Project,
    business_number: str,
    customer_number: str,
) -> ConversationSession:
    session = await get_active_session(db, business_number, customer_number)
    if session and session.active_project_code == project.code:
        return session
    return await activate_session(
        db,
        business_number,
        customer_number,
        project.code,
        context={"agent_key": settings.agent_slt_corp_key},
    )


async def _call_agent(normalized: dict, agent_session_id: str) -> dict:
    payload = {
        "message": _agent_message(normalized),
        "formSubmission": None,
        "customerName": normalized.get("customer_name") or "",
        "customerEmail": "",
        "customerPhone": normalized.get("customer_number"),
        "businessNumber": normalized.get("business_number"),
        "sessionId": agent_session_id,
        "messageId": normalized.get("message_id"),
        "timestamp": normalized.get("timestamp") or datetime.now(timezone.utc).isoformat(),
    }
    session_url = _agent_api_url(
        f"/v1/public/sessions/{agent_session_id}/messages"
    )
    async with httpx.AsyncClient(timeout=settings.agent_timeout_seconds) as client:
        response = await client.post(
            session_url,
            json=payload,
            headers=_agent_headers(),
        )
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict):
        raise ValueError("Agent response must be a JSON object")
    return body


async def _create_agent_session() -> str:
    last_error: Exception | None = None
    for attempt in range(1, MAX_AGENT_ATTEMPTS + 1):
        try:
            async with httpx.AsyncClient(timeout=settings.agent_timeout_seconds) as client:
                response = await client.post(
                    _agent_api_url("/v1/public/sessions"),
                    json={"agentKey": settings.agent_slt_corp_key},
                    headers=_agent_headers(),
                )
            response.raise_for_status()
            body = response.json()
            session_id = body.get("sessionId") if isinstance(body, dict) else None
            if not session_id:
                raise ValueError("Agent session response did not contain sessionId")
            return str(session_id)
        except (httpx.HTTPStatusError, httpx.RequestError, ValueError) as error:
            last_error = error
            status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else None
            retryable = status is None or status >= 500 or status in {408, 429}
            if not retryable or attempt == MAX_AGENT_ATTEMPTS:
                break
            await asyncio.sleep(0.1 * (2 ** (attempt - 1)))
    if last_error is None:
        raise RuntimeError("Agent session creation failed without an error")
    raise last_error


async def _call_with_retries(normalized: dict, agent_session_id: str) -> dict:
    last_error: Exception | None = None
    for attempt in range(1, MAX_AGENT_ATTEMPTS + 1):
        try:
            return await _call_agent(normalized, agent_session_id)
        except (httpx.HTTPStatusError, httpx.RequestError, ValueError) as error:
            last_error = error
            status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else None
            retryable = status is None or status >= 500 or status in {408, 429}
            if not retryable or attempt == MAX_AGENT_ATTEMPTS:
                break
            await asyncio.sleep(0.1 * (2 ** (attempt - 1)))
    if last_error is None:
        raise RuntimeError("Agent request failed without an error")
    raise last_error


async def _send_reply(
    db: AsyncSession,
    project: Project,
    normalized: dict,
    text: str,
    reply_mode: str | None = None,
) -> list[str]:
    if reply_mode in {"voice", "both"}:
        from app.core.metrics import TTS_FAILURES
        from app.services.voice_pipeline import synthesize_and_host

        try:
            hosted = await synthesize_and_host(
                text,
                normalized.get("transcript_language"),
            )
            to_number = str(normalized["customer_number"])
            from_number = str(normalized["business_number"])
            number, provider = await _provider_for_business(db, from_number)
            if reply_mode == "voice":
                result, payload = await provider.send_message(number, {
                    "operation": "media", "request": MediaRequest(
                        to_number=to_number,
                        media_type="audio",
                        media_url=hosted.url,
                        channel="FLOW",
                    )
                })
            else:
                text_items = [
                    MultiMessageItem(type="text", text=chunk, channel="FLOW")
                    for chunk in _split_text(text)
                ]
                result, payload = await provider.send_message(number, {
                    "operation": "multiple", "request": MultiMessageRequest(
                        to_number=to_number,
                        messages=[
                            *text_items,
                            MultiMessageItem(
                                type="media",
                                mediaType="audio",
                                mediaUrl=hosted.url,
                                channel="FLOW",
                            ),
                        ],
                    )
                })
            response_data = result.get("data") if isinstance(result, dict) else []
            ids = response_data if isinstance(response_data, list) else []
            for message_id in ids:
                await log_message(
                    db,
                    direction="outbound",
                    project_code=project.code,
                    payload=payload,
                    business_number=from_number,
                    customer_number=to_number,
                    message_type="audio" if reply_mode == "voice" else "msgList",
                    ada_message_id=str(message_id),
                    status="accepted",
                )
            return [text]
        except Exception:
            TTS_FAILURES.inc()
            logger.exception("Voice reply preparation or send failed; falling back to text")

    replies = []
    number, provider = await _provider_for_business(db, str(normalized["business_number"]))
    for chunk in _split_text(text):
        request = TextRequest(
            to_number=str(normalized["customer_number"]),
            text=chunk,
            channel="FLOW",
        )
        result, payload = await provider.send_message(number, {"operation": "text", "request": request})
        response_data = result.get("data") if isinstance(result, dict) else None
        ada_message_id = None
        if isinstance(response_data, list) and response_data:
            ada_message_id = str(response_data[0])
        elif isinstance(response_data, dict) and response_data.get("id"):
            ada_message_id = str(response_data["id"])
        await log_message(
            db,
            direction="outbound",
            project_code=project.code,
            payload=payload,
            business_number=str(normalized["business_number"]),
            customer_number=str(normalized["customer_number"]),
            message_type="text",
            ada_message_id=ada_message_id,
            status="accepted",
        )
        replies.append(chunk)
    return replies


async def forward_to_slt_corp(
    db: AsyncSession,
    project: Project,
    payload: dict,
    *,
    reply_mode: str | None = None,
) -> dict:
    from app.services.project_forwarder import normalize_ada_payload

    normalized = normalize_ada_payload(payload, project)
    business_number = str(normalized.get("business_number") or "")
    customer_number = str(normalized.get("customer_number") or "")
    session = await _ensure_session(db, project, business_number, customer_number)
    context = _session_context(session)
    agent_session_id = context.get("agent_session_id")

    try:
        if not agent_session_id:
            agent_session_id = await _create_agent_session()
            context["agent_session_id"] = agent_session_id
            session.context_json = json.dumps(context, ensure_ascii=False)
            await db.commit()
        response = await _call_with_retries(normalized, str(agent_session_id))
        reply = str(response.get("message") or "").strip()
        if not reply or str(response.get("status") or "").casefold() in {"error", "failed"}:
            raise ValueError("Agent response did not contain a usable message")
    except (httpx.HTTPStatusError, httpx.RequestError, ValueError) as error:
        await record_dead_letter(
            db,
            project_code=project.code,
            target_url=_agent_api_url("/v1/public/sessions"),
            business_number=business_number,
            customer_number=customer_number,
            ada_message_id=_message_id(payload),
            attempts=MAX_AGENT_ATTEMPTS,
            error=f"{type(error).__name__}: {error}",
            payload=payload,
        )
        logger.exception("SLT Corp agent request failed; sending fallback")
        response = {"error": str(error)}
        reply = FALLBACK_TEXT

    replies = await _send_reply(db, project, normalized, reply, reply_mode)
    await refresh_session(db, session)
    return {
        "routed": True,
        "project_code": project.code,
        "agent_session_id": str(agent_session_id) if agent_session_id else None,
        "agent_response": response,
        "replies": replies,
    }
