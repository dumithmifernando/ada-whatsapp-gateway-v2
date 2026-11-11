import logging
import time
import asyncio
from contextlib import suppress

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.metrics import (
    STT_FAILURES,
    VOICE_MESSAGES,
    VOICE_PIPELINE_SECONDS,
)
from app.db.session import SessionLocal
from app.models.schemas import TextRequest
from app.services.ada_client import ada_client
from app.providers.ada import AdaProvider
from app.providers.factory import get_provider
from app.services.media_service import HostedAudio, check_audio_duration, download_audio, host_audio
from app.services.message_logger import log_message
from app.services.router_service import route_incoming
from app.services.voice_client import get_voice_provider
from app.services.metering import record_usage


logger = logging.getLogger(__name__)

VOICE_UNDERSTAND_FALLBACK = "Sorry, I couldn't understand your voice message. Please try again or type your message."
VOICE_STT_FALLBACK = "I couldn't transcribe that voice message right now. Please type your message instead."
_customer_locks: dict[tuple[str, str], asyncio.Lock] = {}


def _audio_mime(payload: dict) -> str:
    raw = payload.get("mediaMIME") or (payload.get("data") or {}).get("mediaMIME") or ""
    return str(raw).split(";", 1)[0].strip().lower()


def _text_payload(payload: dict, transcript: str, language: str | None) -> dict:
    result = dict(payload)
    data = dict(payload.get("data") or {})
    result.update(
        {
            "type": "text",
            "text": transcript,
            "input_type": "voice",
            "transcript": transcript,
            "transcript_language": language,
        }
    )
    data.update(
        {
            "type": "text",
            "text": transcript,
            "transcript": transcript,
            "transcript_language": language,
        }
    )
    result["data"] = data
    return result


async def _send_fallback(db: AsyncSession, payload: dict, text: str, reason: str) -> None:
    business = str(payload.get("accountNo") or "")
    customer = str(payload.get("fromNo") or (payload.get("data") or {}).get("custNo") or "")
    if not business or not customer:
        logger.warning("Voice fallback skipped because sender or customer is missing: %s", reason)
        return
    from app.services.project_registry import get_number
    number = await get_number(db, business)
    if number is None:
        raise ValueError("WhatsApp number not found")
    provider = get_provider(number)
    if isinstance(provider, AdaProvider):
        provider.client = ada_client
    result, ada_payload = await provider.send_message(
        number,
        {"operation": "text", "request": TextRequest(to_number=customer, text=text)},
    )
    ids = result.get("data") if isinstance(result, dict) else []
    message_id = str(ids[0]) if isinstance(ids, list) and ids else None
    await log_message(
        db,
        direction="outbound",
        payload=ada_payload,
        business_number=business,
        customer_number=customer,
        message_type="text",
        ada_message_id=message_id,
        status="accepted",
    )
    logger.info("Voice fallback sent: reason=%s", reason)


async def process_voice_payload(payload: dict) -> None:
    started = time.perf_counter()
    VOICE_MESSAGES.inc()
    business = str(payload.get("accountNo") or "")
    customer = str(payload.get("fromNo") or (payload.get("data") or {}).get("custNo") or "")
    lock = _customer_locks.setdefault((business, customer), asyncio.Lock())
    async with lock:
        async with SessionLocal() as db:
            try:
                if not settings.voice_enabled:
                    return
                from app.services.project_registry import enabled_bindings_for_number, get_project
                project_code = str(payload.get("projectCode") or (payload.get("data") or {}).get("projectCode") or "")
                project = await get_project(db, project_code) if project_code else None
                if project is None:
                    bindings = await enabled_bindings_for_number(db, business)
                    if len(bindings) == 1:
                        project = bindings[0].project
                if project is not None:
                    await record_usage(db, project, channel_type="voice", units=1, unit_type="message")
                media_url = payload.get("mediaURL") or (payload.get("data") or {}).get("mediaURL")
                if not media_url:
                    raise ValueError("Voice payload has no mediaURL")
                audio, response_mime = await download_audio(str(media_url))
                await check_audio_duration(audio, _audio_mime(payload) or response_mime)
                mime = _audio_mime(payload) or response_mime
                transcript = await get_voice_provider().transcribe(
                    audio,
                    mime,
                    settings.voice_language_codes,
                )
                if not transcript.text:
                    await _send_fallback(db, payload, VOICE_UNDERSTAND_FALLBACK, "empty_transcript")
                    return
                transformed = _text_payload(payload, transcript.text, transcript.language)
                await route_incoming(
                    db,
                    transformed,
                    reply_mode=settings.voice_reply_mode,
                )
            except Exception as error:
                if "transcri" in str(error).lower() or "google" in type(error).__module__.lower():
                    STT_FAILURES.inc()
                logger.exception("Voice pipeline failed; sending text fallback")
                with suppress(Exception):
                    await _send_fallback(db, payload, VOICE_STT_FALLBACK, type(error).__name__)
            finally:
                VOICE_PIPELINE_SECONDS.observe(time.perf_counter() - started)


async def synthesize_and_host(text: str, language: str | None):
    provider = get_voice_provider()
    result = await provider.synthesize(
        text[: settings.voice_tts_max_chars],
        language or settings.voice_language_codes[0],
    )
    if settings.voice_hosting == "ada_upload":
        from types import SimpleNamespace
        number = SimpleNamespace(business_number=settings.ada_sender_number, provider="ada")
        provider = get_provider(number)
        if isinstance(provider, AdaProvider):
            provider.client = ada_client
        body = await provider.upload_media(
            f"tts.{result.extension}",
            result.content,
            result.content_type,
        )
        candidates = [body]
        while candidates:
            candidate = candidates.pop()
            if isinstance(candidate, dict):
                for key in ("url", "mediaUrl", "media_url"):
                    if candidate.get(key):
                        return HostedAudio(
                            url=str(candidate[key]),
                            content_type=result.content_type,
                            expires_at=time.time() + settings.voice_media_ttl_seconds,
                        )
                candidates.extend(candidate.values())
            elif isinstance(candidate, list):
                candidates.extend(candidate)
        raise ValueError("ADA media upload did not return a usable public audio URL")
    return host_audio(result.content, result.content_type, result.extension)
