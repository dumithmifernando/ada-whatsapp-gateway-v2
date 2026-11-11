from types import SimpleNamespace

import httpx
import pytest
import respx
from cryptography.fernet import Fernet

from app.core.config import settings
from app.providers.exceptions import SproutError
from app.providers.sprout import SproutProvider


@pytest.fixture
def sprout_number(monkeypatch):
    token = "sprout-secret-token"
    monkeypatch.setattr(settings, "field_encryption_key", Fernet.generate_key().decode())
    from app.core.encryption import encrypt

    return SimpleNamespace(
        provider_key_enc=encrypt(token),
        phone_number_id="phone-123",
        waba_id="waba-123",
        business_number="+94710000001",
    ), token


@pytest.mark.asyncio
@respx.mock
async def test_sprout_provider_covers_templates_calls_and_messages(sprout_number):
    number, token = sprout_number
    routes = [
        respx.get("https://sprout.test/whatsapp-gw/api/waba-123/message_templates").mock(
            return_value=httpx.Response(200, json={"data": []})
        ),
        respx.post("https://sprout.test/whatsapp-gw/api/waba-123/message_templates").mock(
            return_value=httpx.Response(200, json={"id": "template-1"})
        ),
        respx.post("https://sprout.test/whatsapp-gw/api/template-1").mock(
            return_value=httpx.Response(200, json={"ok": True})
        ),
        respx.delete("https://sprout.test/whatsapp-gw/api/waba-123/message_templates").mock(
            return_value=httpx.Response(200, json={"ok": True})
        ),
        respx.post("https://sprout.test/whatsapp-gw/api/phone-123/messages").mock(
            return_value=httpx.Response(200, json={"messages": [{"id": "m-1"}]})
        ),
        respx.post("https://sprout.test/whatsapp-gw/api/phone-123/calls").mock(
            return_value=httpx.Response(200, json={"call_id": "c-1"})
        ),
        respx.get("https://sprout.test/whatsapp-gw/api/phone-123/settings").mock(
            return_value=httpx.Response(200, json={"enabled": True})
        ),
        respx.post("https://sprout.test/whatsapp-gw/api/phone-123/settings").mock(
            return_value=httpx.Response(200, json={"enabled": False})
        ),
        respx.get("https://sprout.test/whatsapp-gw/api/phone-123/call_permissions").mock(
            return_value=httpx.Response(200, json={"allowed": True})
        ),
    ]

    async with httpx.AsyncClient() as client:
        provider = SproutProvider("https://sprout.test/whatsapp-gw/api", client)
        assert await provider.list_templates(number, page=1) == {"data": []}
        assert await provider.create_template(number, {"name": "welcome"}) == {"id": "template-1"}
        assert await provider.edit_template(number, "template-1", {"components": []}) == {"ok": True}
        assert await provider.delete_template(number, "template-1", "welcome") == {"ok": True}
        result, body = await provider.send_message(
            number,
            {"operation": "text", "request": SimpleNamespace(to_number="+94771234567", text="Hello")},
        )
        assert result["messages"][0]["id"] == "m-1"
        assert body["to"] == "94771234567"
        assert await provider.call_action(number, {"action": "connect"}) == {"call_id": "c-1"}
        assert await provider.get_call_settings(number) == {"enabled": True}
        assert await provider.set_call_settings(number, {"enabled": False}) == {"enabled": False}
        assert await provider.get_call_permission(number, "94771234567") == {"allowed": True}

    for route in routes:
        assert route.calls[0].request.headers["Authorization"] == f"Bearer {token}"


@pytest.mark.asyncio
@respx.mock
async def test_sprout_error_shapes_and_retry_flags(sprout_number):
    number, _ = sprout_number
    gateway = respx.get("https://sprout.test/whatsapp-gw/api/phone-123/settings").mock(
        return_value=httpx.Response(402, json={"error": "insufficient tokens", "code": "INSUFFICIENT_TOKENS"})
    )
    platform = respx.get("https://sprout.test/whatsapp-gw/api/phone-123/call_permissions").mock(
        return_value=httpx.Response(
            400,
            json={"error": {"code": 138006, "message": "No call permission", "type": "OAuthException"}},
        )
    )

    async with httpx.AsyncClient() as client:
        provider = SproutProvider("https://sprout.test/whatsapp-gw/api", client)
        with pytest.raises(SproutError) as error:
            await provider.get_call_settings(number)
        assert error.value.code == "INSUFFICIENT_TOKENS"
        assert error.value.retryable is False
        with pytest.raises(SproutError) as error:
            await provider.get_call_permission(number, "94771234567")
        assert error.value.code == "138006"
        assert error.value.retryable is False

    assert gateway.call_count == 1
    assert platform.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_get_retries_transport_error_but_message_post_does_not(sprout_number):
    number, _ = sprout_number
    get_route = respx.get("https://sprout.test/whatsapp-gw/api/waba-123/message_templates")
    get_route.side_effect = [
        httpx.ConnectError("temporary failure"),
        httpx.Response(200, json={"data": []}),
    ]
    post_route = respx.post("https://sprout.test/whatsapp-gw/api/phone-123/messages")
    post_route.side_effect = httpx.ConnectError("temporary failure")

    async with httpx.AsyncClient() as client:
        provider = SproutProvider("https://sprout.test/whatsapp-gw/api", client)
        assert await provider.list_templates(number) == {"data": []}
        with pytest.raises(httpx.ConnectError):
            await provider.send_message(
                number,
                {"operation": "text", "request": SimpleNamespace(to_number="+1", text="Hi")},
            )

    assert get_route.call_count == 2
    assert post_route.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_sprout_logs_do_not_contain_token_or_request_body(sprout_number, caplog):
    number, token = sprout_number
    route = respx.post("https://sprout.test/whatsapp-gw/api/phone-123/calls").mock(
        return_value=httpx.Response(400, json={"error": "SIP not allowed", "code": "SIP_NOT_ALLOWED"})
    )

    async with httpx.AsyncClient() as client:
        provider = SproutProvider("https://sprout.test/whatsapp-gw/api", client)
        with pytest.raises(SproutError):
            await provider.call_action(number, {"action": "connect", "to": "+94771234567"})

    assert route.call_count == 1
    assert token not in caplog.text
    assert "94771234567" not in caplog.text
