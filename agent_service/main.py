from __future__ import annotations

import asyncio
import secrets
from collections import defaultdict
from dataclasses import dataclass, field

import httpx
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException

from agent_service.config import (
    CompanyConfig,
    handoff_keyword,
    load_company_configs,
    max_history_turns,
    mock_mode,
    request_timeout_seconds,
)
from agent_service.provider import AnthropicProvider, LLMProvider, MockProvider


@dataclass
class AgentState:
    processed_message_ids: set[str] = field(default_factory=set)
    histories: dict[tuple[str, str], list[dict]] = field(
        default_factory=lambda: defaultdict(list)
    )
    handed_off: set[tuple[str, str]] = field(default_factory=set)


app = FastAPI(title="Reference Company Agent Service")
state = AgentState()
provider: LLMProvider = MockProvider() if mock_mode() else AnthropicProvider()


def _companies() -> dict[str, CompanyConfig]:
    return load_company_configs()


def _company_or_404(company_slug: str) -> CompanyConfig:
    company = _companies().get(company_slug)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    return company


async def _send_reply(company: CompanyConfig, to_number: str, text: str) -> None:
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(
            f"{company.gateway_url}/api/messages/text",
            headers={
                "X-Project-Code": company.gateway_project_code,
                "X-Project-Key": company.gateway_api_key,
            },
            json={
                "to_number": to_number,
                "from_number": company.business_number,
                "text": text,
            },
        )
        response.raise_for_status()


async def _process_message(company: CompanyConfig, payload: dict) -> None:
    sender = str(payload.get("sender_phone") or payload.get("customer_number") or "")
    message = str(payload.get("text") or "")
    conversation = (company.slug, sender)
    if conversation in state.handed_off:
        return
    if handoff_keyword() in message.casefold():
        state.handed_off.add(conversation)
        return

    history = state.histories[conversation]
    try:
        reply = await asyncio.wait_for(
            provider.reply(company, history, message),
            timeout=request_timeout_seconds(),
        )
    except Exception:
        reply = "We are unable to respond automatically right now. A human agent will follow up."

    history.extend(
        [
            {"role": "user", "content": message},
            {"role": "assistant", "content": reply},
        ]
    )
    del history[:-max_history_turns()]
    await _send_reply(company, sender, reply)


@app.post("/{company_slug}/inbound")
async def inbound(
    company_slug: str,
    payload: dict,
    background_tasks: BackgroundTasks,
    x_gateway_secret: str | None = Header(default=None),
):
    company = _company_or_404(company_slug)
    if not x_gateway_secret or not secrets.compare_digest(
        x_gateway_secret, company.gateway_secret
    ):
        raise HTTPException(status_code=401, detail="Invalid gateway secret")

    message_id = str(payload.get("message_id") or "")
    if not message_id:
        raise HTTPException(status_code=422, detail="message_id is required")
    if message_id in state.processed_message_ids:
        return {"accepted": True, "duplicate": True}
    state.processed_message_ids.add(message_id)
    background_tasks.add_task(_process_message, company, payload)
    return {"accepted": True, "duplicate": False}
