from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from agent_service import main as agent_main
from agent_service.config import CompanyConfig


@pytest.fixture
def configured_agent(monkeypatch):
    company = CompanyConfig(
        slug="billing",
        gateway_secret="agent-secret",
        gateway_api_key="project-api-key",
        gateway_project_code="billing",
        gateway_url="http://gateway.test",
        business_number="94710000001",
    )
    monkeypatch.setattr(agent_main, "_companies", lambda: {"billing": company})
    monkeypatch.setattr(agent_main, "provider", AsyncMock())
    agent_main.state.processed_message_ids.clear()
    agent_main.state.histories.clear()
    agent_main.state.handed_off.clear()
    return company


@pytest.mark.asyncio
async def test_agent_rejects_wrong_gateway_secret(configured_agent):
    transport = ASGITransport(app=agent_main.app)
    async with AsyncClient(transport=transport, base_url="http://agent.test") as client:
        response = await client.post(
            "/billing/inbound",
            headers={"X-Gateway-Secret": "wrong"},
            json={"message_id": "message-1", "sender_phone": "94771234567"},
        )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_agent_processes_duplicate_message_once(configured_agent, monkeypatch):
    agent_main.provider.reply.return_value = "reply"
    send_reply = AsyncMock()
    monkeypatch.setattr(agent_main, "_send_reply", send_reply)
    payload = {
        "message_id": "message-1",
        "sender_phone": "94771234567",
        "text": "hello",
    }
    transport = ASGITransport(app=agent_main.app)
    async with AsyncClient(transport=transport, base_url="http://agent.test") as client:
        first = await client.post(
            "/billing/inbound",
            headers={"X-Gateway-Secret": "agent-secret"},
            json=payload,
        )
        second = await client.post(
            "/billing/inbound",
            headers={"X-Gateway-Secret": "agent-secret"},
            json=payload,
        )

    assert first.status_code == 200
    assert second.json() == {"accepted": True, "duplicate": True}
    assert agent_main.provider.reply.await_count == 1
    send_reply.assert_awaited_once()
