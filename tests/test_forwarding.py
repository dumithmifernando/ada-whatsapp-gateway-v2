from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models.entities import DeadLetter
from app.services import project_forwarder
from app.services.project_forwarder import forward_to_project


class FakeResponse:
    def __init__(self, status_code: int, text: str):
        self.status_code = status_code
        self.text = text

    def raise_for_status(self):
        if self.status_code >= 400:
            request = httpx.Request("POST", "http://billing.test/api/whatsapp/incoming")
            response = httpx.Response(self.status_code, text=self.text, request=request)
            raise httpx.HTTPStatusError("downstream failure", request=request, response=response)


class FakeClient:
    def __init__(self, outcomes):
        self.outcomes = iter(outcomes)
        self.calls = 0
        self.last_kwargs = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        return False

    async def post(self, *args, **kwargs):
        self.calls += 1
        self.last_kwargs = kwargs
        outcome = next(self.outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.mark.asyncio
async def test_forwarding_retries_transient_failure_then_succeeds(
    db_session, single_project, monkeypatch
):
    client = FakeClient([FakeResponse(503, "busy"), FakeResponse(200, "accepted")])
    monkeypatch.setattr(project_forwarder.httpx, "AsyncClient", lambda timeout: client)
    monkeypatch.setattr(project_forwarder.asyncio, "sleep", AsyncMock())

    result = await forward_to_project(
        db_session,
        single_project,
        {"accountNo": "94710000001", "fromNo": "94771234567", "text": "hello"},
    )

    assert result["target_status"] == 200
    assert client.calls == 2
    assert client.last_kwargs["headers"]["X-Gateway-Secret"] == "billing-secret"
    assert (await db_session.execute(select(DeadLetter))).scalars().all() == []


@pytest.mark.asyncio
async def test_downstream_contract_payload_and_headers(db_session, single_project, monkeypatch):
    client = FakeClient([FakeResponse(200, "accepted")])
    monkeypatch.setattr(project_forwarder.httpx, "AsyncClient", lambda timeout: client)
    payload = {
        "eventType": "Message",
        "accountNo": "94710000001",
        "accountName": "Test Number",
        "fromNo": "94771234567",
        "fromName": "Test Customer",
        "type": "text",
        "text": "check my bill",
        "data": {"id": "contract-message-1"},
    }

    await forward_to_project(db_session, single_project, payload)

    sent = client.last_kwargs["json"]
    assert client.last_kwargs["headers"] == {
        "X-Gateway-Project": "billing-test",
        "X-Gateway-Secret": "billing-secret",
        "Idempotency-Key": "contract-message-1",
    }
    assert sent["project_code"] == "billing-test"
    assert sent["customer_number"] == "94771234567"
    assert sent["message_id"] == "contract-message-1"
    assert sent["text"] == "check my bill"
    assert sent["raw"] == payload


@pytest.mark.asyncio
async def test_forwarding_records_dead_letter_and_returns_502(
    db_session, single_project, monkeypatch
):
    request = httpx.Request("POST", "http://billing.test/api/whatsapp/incoming")
    client = FakeClient([httpx.ConnectError("offline", request=request)] * 3)
    monkeypatch.setattr(project_forwarder.httpx, "AsyncClient", lambda timeout: client)
    monkeypatch.setattr(project_forwarder.asyncio, "sleep", AsyncMock())

    with pytest.raises(HTTPException) as error:
        await forward_to_project(
            db_session,
            single_project,
            {
                "accountNo": "94710000001",
                "fromNo": "94771234567",
                "text": "hello",
            },
        )

    assert error.value.status_code == 502
    assert client.calls == 3
    dead_letter = (await db_session.execute(select(DeadLetter))).scalar_one()
    assert dead_letter.project_code == "billing-test"
    assert dead_letter.attempts == 3
    assert dead_letter.status == "pending"