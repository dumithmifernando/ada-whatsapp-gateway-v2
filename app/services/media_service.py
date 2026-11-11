import asyncio
import logging
import secrets
import time
from dataclasses import dataclass

import httpx

from app.core.config import settings
from app.services.token_manager import token_manager


logger = logging.getLogger(__name__)


@dataclass
class HostedAudio:
    url: str
    content_type: str
    expires_at: float


_audio_store: dict[str, tuple[bytes, str, float]] = {}


async def download_audio(media_url: str) -> tuple[bytes, str]:
    token = await token_manager.get_token()
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(timeout=settings.voice_timeout_seconds) as client:
        response = await client.get(media_url, headers=headers)
        if response.status_code in {401, 403}:
            logger.info("ADA media download rejected bearer token; retrying without auth")
            response = await client.get(media_url)
    response.raise_for_status()
    content = response.content
    if len(content) > settings.voice_max_bytes:
        raise ValueError("Voice media exceeds VOICE_MAX_BYTES")
    return content, response.headers.get("content-type", "application/octet-stream").split(";", 1)[0].lower()


def host_audio(content: bytes, content_type: str, extension: str) -> HostedAudio:
    if not settings.public_base_url:
        raise RuntimeError("PUBLIC_BASE_URL is required for self-hosted voice replies")
    token = secrets.token_urlsafe(24)
    expires_at = time.time() + settings.voice_media_ttl_seconds
    _audio_store[token] = (content, content_type, expires_at)
    return HostedAudio(
        url=f"{settings.public_base_url.rstrip('/')}/media/tts/{token}.{extension}",
        content_type=content_type,
        expires_at=expires_at,
    )


def get_hosted_audio(token: str) -> tuple[bytes, str] | None:
    entry = _audio_store.get(token)
    if not entry:
        return None
    content, content_type, expires_at = entry
    if expires_at <= time.time():
        _audio_store.pop(token, None)
        return None
    return content, content_type


async def check_audio_duration(content: bytes, suffix: str) -> None:
    if settings.voice_max_seconds <= 0:
        return
    try:
        process = await asyncio.create_subprocess_exec(
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            "-",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError:
        logger.info("ffprobe is not installed; skipping audio duration validation")
        return
    output, _ = await process.communicate(content)
    if process.returncode != 0:
        logger.info("ffprobe unavailable or unable to inspect %s audio duration", suffix)
        return
    try:
        duration = float(output.decode().strip())
    except ValueError:
        return
    if duration > settings.voice_max_seconds:
        raise ValueError("Voice media exceeds VOICE_MAX_SECONDS")
