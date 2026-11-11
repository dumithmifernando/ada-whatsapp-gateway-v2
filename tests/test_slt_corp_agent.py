import json

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.entities import (
    ConversationSession,
    DeadLetter,
    Project,
    ProjectNumberBinding,
    WhatsAppNumber,
)
from app.services import agent_client, router_service
from app.services.session_manager import activate_session
from app.api.webhook import process_ada_payload


def _payload(message_id="wa-1", text="hello"):
    return {
        "eventType": "Message",
        "accountNo": "94710000001",
        "fromNo": "94771234567",
        "fromName": "Test Customer",
        "type": "text",
        "text": text,
        "timestamp": "2026-11-04T17:00:00Z",
        "data": {"id": message_id, "custNo": "94771234567", "type": "text", "text": text},
    }


async def _slt_project(db_session):
    project = Project(
        code="slt-corp",
        name="SLT Support",
        base_url="https://relay-ai-callcenter.duckdns.org/slt-corp",
        incoming_path="/",
        gateway_secret="gateway-secret",
        enabled=True,
    )
    number = WhatsAppNumber(
        business_number="94710000001",
        display_name="SLT WhatsApp",
        enabled=True,
    )
    db_session.add(
        ProjectNumberBinding(
            project=project,
            whatsapp_number=number,
            menu_label="SLT Support",
            route_keywords_json='["slt", "support"]',
            enabled=True,
        )
    )
    await db_session.commit()
    await db_session.refresh(project)
    return project


class _FakeResponse:
    def __init__(self, body, status_code=200):
        self._body = body
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            request = httpx.Request("POST", "https://agent.test")
            response = httpx.Response(self.status_code, request=request, json=self._body)
            raise httpx.HTTPStatusError("agent failure", request=request, response=response)

    def json(self):
        return self._body


class _FakeAsyncClient:
    responses = []
    calls = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


@pytest.mark.asyncio
async def test_slt_corp_sync_reply_is_sent_and_session_is_reused(
    db_session, ada_mock, monkeypatch
):
    project = await _slt_project(db_session)
    monkeypatch.setattr(settings, "agent_slt_corp_api_key", None)
    _FakeAsyncClient.responses = [
        _FakeResponse({"sessionId": "agent-session-1"}),
        _FakeResponse({"messageId": "agent-msg-1", "message": "Hello from SLT", "status": "completed"}),
        _FakeResponse({"messageId": "agent-msg-2", "message": "Second reply", "status": "completed"}),
    ]
    _FakeAsyncClient.calls = []
    monkeypatch.setattr(agent_client.httpx, "AsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(agent_client, "ada_client", ada_mock)

    first = await router_service.route_incoming(db_session, _payload(),)
    second = await router_service.route_incoming(db_session, _payload("wa-2", "follow up"))

    assert first["replies"] == ["Hello from SLT"]
    assert second["replies"] == ["Second reply"]
    assert len(_FakeAsyncClient.calls) == 3
    assert _FakeAsyncClient.calls[1][1]["json"]["customerPhone"] == "94771234567"
    assert _FakeAsyncClient.calls[2][1]["json"]["sessionId"] == "agent-session-1"
    assert ada_mock.send_text.await_count == 2
    session = (
        await db_session.execute(
            select(ConversationSession).where(
                ConversationSession.active_project_code == project.code
            )
        )
    ).scalar_one()
    assert json.loads(session.context_json)["agent_session_id"] == "agent-session-1"


@pytest.mark.asyncio
async def test_slt_corp_retries_timeout_and_5xx_and_records_dead_letter_on_final_failure(
    db_session, ada_mock, monkeypatch
):
    project = await _slt_project(db_session)
    await activate_session(db_session, "94710000001", "94771234567", project.code)
    _FakeAsyncClient.responses = [
        _FakeResponse({"sessionId": "agent-session-1"}),
        httpx.ReadTimeout("agent timeout"),
        _FakeResponse({"message": "bad"}, 500),
        _FakeResponse({"message": "bad"}, 500),
        _FakeResponse({"message": "bad"}, 500),
    ]
    _FakeAsyncClient.calls = []
    monkeypatch.setattr(agent_client.httpx, "AsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(agent_client, "ada_client", ada_mock)

    result = await router_service.route_incoming(db_session, _payload())

    assert result["replies"] == [agent_client.FALLBACK_TEXT]
    assert len(_FakeAsyncClient.calls) == 4
    dead_letter = (await db_session.execute(select(DeadLetter))).scalar_one()
    assert dead_letter.project_code == "slt-corp"
    assert dead_letter.attempts == 3
    assert ada_mock.send_text.await_args.args[1].text == agent_client.FALLBACK_TEXT


@pytest.mark.asyncio
async def test_home_closes_slt_corp_session_and_returns_shared_menu(
    db_session, ada_mock
):
    project = await _slt_project(db_session)
    binding = (
        await db_session.execute(
            select(ProjectNumberBinding).where(
                ProjectNumberBinding.project_id == project.id
            )
        )
    ).scalar_one()
    other = Project(
        code="other-project",
        name="Other Project",
        base_url="https://other.example",
        enabled=True,
    )
    db_session.add(
        ProjectNumberBinding(
            project=other,
            whatsapp_number_id=binding.whatsapp_number_id,
            menu_label="Other",
            route_keywords_json='["other"]',
            enabled=True,
        )
    )
    await db_session.commit()
    session = await activate_session(
        db_session, "94710000001", "94771234567", project.code
    )

    result = await router_service.route_incoming(
        db_session, _payload("menu-id", "home")
    )

    assert result["menu_sent"] is True
    await db_session.refresh(session)
    assert session.status == "closed"
    assert ada_mock.send_list.await_count == 1


@pytest.mark.asyncio
async def test_duplicate_webhook_is_not_forwarded_twice(db_session, ada_mock, monkeypatch):
    await _slt_project(db_session)
    _FakeAsyncClient.responses = [
        _FakeResponse({"sessionId": "agent-session-1"}),
        _FakeResponse({"message": "one", "status": "completed"}),
    ]
    monkeypatch.setattr(agent_client.httpx, "AsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(agent_client, "ada_client", ada_mock)

    first = await process_ada_payload(_payload("duplicate-id"), db_session)
    second = await process_ada_payload(_payload("duplicate-id"), db_session)

    assert first["routing"]["replies"] == ["one"]
    assert second == {"ok": True, "duplicate": True}
    assert ada_mock.send_text.await_count == 1
