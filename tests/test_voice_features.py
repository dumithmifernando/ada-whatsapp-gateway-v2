from types import SimpleNamespace

import httpx
import pytest

from app.core.config import settings
from app.models.entities import Project
from app.services import agent_client, media_service
from app.services.project_forwarder import normalize_ada_payload


def test_audio_document_normalizes_to_voice_with_base_mime():
    normalized = normalize_ada_payload(
        {
            "type": "document",
            "mediaMIME": "audio/mpeg; codecs=mp3",
            "mediaURL": "https://ada.test/media/1",
            "fileName": "voice.mp3",
            "accountNo": "94710000001",
            "fromNo": "94771234567",
            "data": {"id": "voice-1", "type": "document"},
        },
        Project(id=1, code="slt-corp", name="SLT"),
    )

    assert normalized["message_type"] == "voice"
    assert normalized["media_mime"] == "audio/mpeg"
    assert normalized["media_url"] == "https://ada.test/media/1"


@pytest.mark.asyncio
async def test_media_download_retries_without_token_after_unauthorized(monkeypatch):
    class FakeClient:
        requests = []

        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, **kwargs):
            self.requests.append(kwargs.get("headers"))
            if len(self.requests) == 1:
                return httpx.Response(401, request=httpx.Request("GET", url))
            return httpx.Response(
                200,
                request=httpx.Request("GET", url),
                content=b"audio",
                headers={"content-type": "audio/ogg; codecs=opus"},
            )

    monkeypatch.setattr(media_service.httpx, "AsyncClient", FakeClient)
    async def get_token():
        return "token"

    monkeypatch.setattr(media_service.token_manager, "get_token", get_token)
    content, mime = await media_service.download_audio("https://ada.test/media/1")

    assert content == b"audio"
    assert mime == "audio/ogg"
    assert FakeClient.requests == [{"Authorization": "Bearer token"}, None]


@pytest.mark.asyncio
async def test_both_reply_uses_text_then_audio_message_list(db_session, ada_mock, monkeypatch):
    project = Project(id=1, code="slt-corp", name="SLT")
    hosted = SimpleNamespace(
        url="https://gateway.test/media/tts/token.ogg",
        content_type="audio/ogg",
    )

    async def fake_synthesize(text, language):
        return hosted

    monkeypatch.setattr("app.services.voice_pipeline.synthesize_and_host", fake_synthesize)
    monkeypatch.setattr(agent_client, "ada_client", ada_mock)

    replies = await agent_client._send_reply(
        db_session,
        project,
        {
            "business_number": "94710000001",
            "customer_number": "94771234567",
            "transcript_language": "en-US",
        },
        "Hello",
        "both",
    )

    assert replies == ["Hello"]
    sent = ada_mock.send_multiple.await_args.args[1]
    assert [item.type for item in sent.messages] == ["text", "media"]
    assert sent.messages[1].mediaType == "audio"
