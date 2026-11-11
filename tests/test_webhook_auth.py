import pytest

from app.core.config import settings


PAYLOAD = {
    "eventType": "TicketCreated",
    "data": {"id": "webhook-auth-test"},
}


@pytest.fixture
def webhook_secret(monkeypatch):
    monkeypatch.setattr(settings, "ada_webhook_secret", "test-webhook-secret")


@pytest.mark.asyncio
async def test_webhook_accepts_correct_header(api_client, webhook_secret):
    response = await api_client.post(
        "/webhooks/ada",
        headers={"X-ADA-Webhook-Secret": "test-webhook-secret"},
        json=PAYLOAD,
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_webhook_accepts_correct_path_secret(api_client, webhook_secret):
    response = await api_client.post(
        "/webhooks/ada/test-webhook-secret",
        json=PAYLOAD,
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_webhook_rejects_wrong_header(api_client, webhook_secret):
    response = await api_client.post(
        "/webhooks/ada",
        headers={"X-ADA-Webhook-Secret": "wrong-secret"},
        json=PAYLOAD,
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_webhook_rejects_wrong_path_secret(api_client, webhook_secret):
    response = await api_client.post(
        "/webhooks/ada/wrong-secret",
        json=PAYLOAD,
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_webhook_rejects_missing_secret(api_client, webhook_secret):
    response = await api_client.post("/webhooks/ada", json=PAYLOAD)

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_webhook_rejects_non_ascii_secret_without_server_error(api_client, monkeypatch):
    monkeypatch.setattr(settings, "ada_webhook_secret", "秘密")

    response = await api_client.post(
        "/webhooks/ada",
        headers={"X-ADA-Webhook-Secret": "wrong"},
        json=PAYLOAD,
    )

    assert response.status_code == 401
