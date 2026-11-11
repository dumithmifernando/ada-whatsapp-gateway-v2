import asyncio
import base64
import logging
from dataclasses import dataclass
from abc import ABC, abstractmethod

import httpx

from app.core.config import settings


logger = logging.getLogger(__name__)


@dataclass
class Transcript:
    text: str
    language: str | None


@dataclass
class AudioResult:
    content: bytes
    content_type: str
    extension: str


class SpeechToTextProvider(ABC):
    @abstractmethod
    async def transcribe(self, audio_bytes: bytes, mime: str, language_codes: list[str]) -> Transcript:
        raise NotImplementedError


class TextToSpeechProvider(ABC):
    @abstractmethod
    async def synthesize(self, text: str, language: str, voice: str | None = None) -> AudioResult:
        raise NotImplementedError


class VoiceProvider(SpeechToTextProvider, TextToSpeechProvider):
    pass


def _stt_encoding(mime: str) -> str:
    return {
        "audio/ogg": "OGG_OPUS",
        "audio/mpeg": "MP3",
        "audio/mp3": "MP3",
        "audio/amr": "AMR",
        "audio/amr-wb": "AMR_WB",
        "audio/webm": "WEBM_OPUS",
    }.get(mime, "")


class GoogleVoiceProvider:
    async def _access_token(self) -> str:
        def load_token() -> str:
            import google.auth
            from google.auth.transport.requests import Request

            credentials, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/cloud-platform"]
            )
            credentials.refresh(Request())
            if not credentials.token:
                raise RuntimeError("Google credentials did not return an access token")
            return credentials.token

        return await asyncio.to_thread(load_token)

    async def _request(self, url: str, body: dict) -> dict:
        token = await self._access_token()
        last_error: Exception | None = None
        for attempt in range(1, 4):
            try:
                async with httpx.AsyncClient(timeout=settings.voice_timeout_seconds) as client:
                    response = await client.post(
                        url,
                        json=body,
                        headers={"Authorization": f"Bearer {token}"},
                    )
                if response.status_code >= 500 and attempt < 3:
                    await asyncio.sleep(0.1 * (2 ** (attempt - 1)))
                    continue
                response.raise_for_status()
                result = response.json()
                if not isinstance(result, dict):
                    raise ValueError("Google voice response must be an object")
                return result
            except (httpx.RequestError, httpx.HTTPStatusError, ValueError) as error:
                last_error = error
                if attempt == 3:
                    break
                await asyncio.sleep(0.1 * (2 ** (attempt - 1)))
        if last_error is None:
            raise RuntimeError("Google voice request failed without an error")
        raise last_error

    async def transcribe(self, audio_bytes: bytes, mime: str, language_codes: list[str]) -> Transcript:
        encoding = _stt_encoding(mime)
        if not encoding:
            raise ValueError(f"Unsupported Google STT MIME type: {mime}")
        response = await self._request(
            "https://speech.googleapis.com/v1/speech:recognize",
            {
                "config": {
                    "encoding": encoding,
                    "languageCode": language_codes[0],
                    "alternativeLanguageCodes": language_codes[1:],
                    "enableAutomaticPunctuation": True,
                },
                "audio": {"content": base64.b64encode(audio_bytes).decode("ascii")},
            },
        )
        results = response.get("results") or []
        alternatives = results[0].get("alternatives") if results else []
        first = alternatives[0] if alternatives else {}
        return Transcript(
            text=str(first.get("transcript") or "").strip(),
            language=first.get("languageCode") or language_codes[0],
        )

    async def synthesize(self, text: str, language: str, voice: str | None = None) -> AudioResult:
        audio_encoding = "OGG_OPUS" if settings.voice_tts_format == "ogg" else "MP3"
        response = await self._request(
            "https://texttospeech.googleapis.com/v1/text:synthesize",
            {
                "input": {"text": text},
                "voice": {"languageCode": language, "ssmlGender": "NEUTRAL", **({"name": voice} if voice else {})},
                "audioConfig": {"audioEncoding": audio_encoding},
            },
        )
        encoded = response.get("audioContent")
        if not encoded:
            raise ValueError("Google TTS response did not contain audioContent")
        return AudioResult(
            content=base64.b64decode(encoded),
            content_type="audio/ogg" if settings.voice_tts_format == "ogg" else "audio/mpeg",
            extension=settings.voice_tts_format,
        )


class CustomHTTPVoiceProvider:
    async def transcribe(self, audio_bytes: bytes, mime: str, language_codes: list[str]) -> Transcript:
        raise NotImplementedError("VOICE_PROVIDER=custom_http requires a custom provider implementation")


class FakeVoiceProvider(VoiceProvider):
    async def transcribe(self, audio_bytes: bytes, mime: str, language_codes: list[str]) -> Transcript:
        return Transcript(text="fake transcript", language=language_codes[0] if language_codes else None)

    async def synthesize(self, text: str, language: str, voice: str | None = None) -> AudioResult:
        return AudioResult(content=text.encode(), content_type="audio/ogg", extension="ogg")



def get_voice_provider() -> VoiceProvider:
    if settings.voice_provider == "google":
        return GoogleVoiceProvider()
    if settings.voice_provider == "fake":
        return FakeVoiceProvider()
    return CustomHTTPVoiceProvider()
