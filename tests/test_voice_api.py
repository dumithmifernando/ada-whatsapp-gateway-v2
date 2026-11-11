import pytest
from unittest.mock import AsyncMock

from app.core.config import settings
from app.models.entities import MessageLog, UsageEvent
from app.services import voice_api


@pytest.mark.asyncio
async def test_internal_voice_transcribe_uses_fake_provider(api_client, db_session, single_project, monkeypatch):
    monkeypatch.setattr(settings, "voice_provider", "fake")
    monkeypatch.setattr(
        voice_api,
        "download_audio",
        AsyncMock(return_value=(b"audio-bytes", "audio/ogg")),
    )

    response = await api_client.post(
        "/v1/internal/voice/transcribe",
        headers={"X-Project-Code": "billing-test", "X-Project-Key": "billing-secret"},
        json={"media_url": "https://ada.test/media/1", "media_mime": "audio/ogg"},
    )

    assert response.status_code == 200
    assert response.json()["text"] == "fake transcript"
    events = (await db_session.execute(
        __import__("sqlalchemy", fromlist=["select"]).select(UsageEvent)
    )).scalars().all()
    assert {(event.unit_type, event.channel_type) for event in events} == {
        ("voice_second", "voice"),
        ("stt_second", "voice"),
    }


@pytest.mark.asyncio
async def test_internal_voice_synthesize_uses_fake_provider(api_client, db_session, single_project, monkeypatch):
    monkeypatch.setattr(settings, "voice_provider", "fake")
    monkeypatch.setattr(settings, "public_base_url", "https://gateway.test")

    response = await api_client.post(
        "/v1/internal/voice/synthesize",
        headers={"X-Project-Code": "billing-test", "X-Project-Key": "billing-secret"},
        json={"text": "hello", "language": "en-US"},
    )

    assert response.status_code == 200
    assert response.json()["media_url"].startswith("https://gateway.test/media/tts/")
    event = (await db_session.execute(
        __import__("sqlalchemy", fromlist=["select"]).select(UsageEvent)
    )).scalars().one()
    assert (event.unit_type, event.units) == ("tts_char", 5)


@pytest.mark.asyncio
async def test_internal_voice_send_sends_audio(api_client, single_project, ada_mock, monkeypatch):
    monkeypatch.setattr(settings, "voice_provider", "fake")
    monkeypatch.setattr(settings, "public_base_url", "https://gateway.test")

    response = await api_client.post(
        "/v1/internal/voice/send",
        headers={"X-Project-Code": "billing-test", "X-Project-Key": "billing-secret"},
        json={"to_number": "94710000002", "text": "hello"},
    )

    assert response.status_code == 200
    assert ada_mock.send_media.await_count == 1
    request = ada_mock.send_media.await_args.args[1]
    assert request.media_type == "audio"
