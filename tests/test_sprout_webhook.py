import hashlib
import hmac
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.encryption import encrypt
from app.models.entities import CallPermission, WhatsAppNumber
from app.services import sprout_webhook


def _signature(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


@pytest.mark.asyncio
async def test_sprout_webhook_valid_invalid_and_unsigned(api_client, db_session, single_project, monkeypatch):
    secret = "sprout-webhook-secret"
    monkeypatch.setattr(
        settings,
        "field_encryption_key",
        __import__("cryptography.fernet", fromlist=["Fernet"]).Fernet.generate_key().decode(),
    )
    number = (
        await db_session.execute(
            select(WhatsAppNumber).where(WhatsAppNumber.business_number == "94710000001")
        )
    ).scalar_one()
    number.webhook_secret_enc = encrypt(secret)
    await db_session.commit()
    process = AsyncMock()
    monkeypatch.setattr(sprout_webhook, "process_sprout_payload", process)
    body = b'{"object":"whatsapp_business_account","entry":[]}'

    response = await api_client.post(
        f"/webhooks/sprout/{number.id}",
        content=body,
        headers={"X-Sprout-Signature-256": _signature(body, secret)},
    )
    assert response.status_code == 200

    response = await api_client.post(
        f"/webhooks/sprout/{number.id}",
        content=body,
        headers={"X-Sprout-Signature-256": "sha256=bad"},
    )
    assert response.status_code == 401

    number.webhook_secret_enc = None
    await db_session.commit()
    response = await api_client.post(f"/webhooks/sprout/{number.id}", content=body)
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_call_permission_reply_upserts_permission(db_session, single_project, monkeypatch):
    monkeypatch.setattr(
        settings,
        "field_encryption_key",
        __import__("cryptography.fernet", fromlist=["Fernet"]).Fernet.generate_key().decode(),
    )
    number = (
        await db_session.execute(
            select(WhatsAppNumber).where(WhatsAppNumber.business_number == "94710000001")
        )
    ).scalar_one()
    monkeypatch.setattr(sprout_webhook, "_forward_event", AsyncMock())
    await sprout_webhook._permission(
        db_session,
        number,
        {
            "id": "permission-message",
            "from": "94771234567",
            "interactive": {
                "call_permission_reply": {
                    "response": "accept",
                    "is_permanent": False,
                    "expiration_timestamp": 4102444800,
                }
            },
        },
    )
    row = (
        await db_session.execute(
            select(CallPermission).where(
                CallPermission.number_id == number.id,
                CallPermission.peer == "94771234567",
            )
        )
    ).scalar_one()
    assert row.status == "accepted"
    assert row.expires_at is not None
