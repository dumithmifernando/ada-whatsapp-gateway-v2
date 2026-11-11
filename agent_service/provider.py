from __future__ import annotations

import os
from typing import Protocol

import httpx

from agent_service.config import CompanyConfig


class LLMProvider(Protocol):
    async def reply(
        self, company: CompanyConfig, history: list[dict], message: str
    ) -> str:
        ...


class MockProvider:
    async def reply(
        self, company: CompanyConfig, history: list[dict], message: str
    ) -> str:
        return f"Thanks for your message. {message}"


class AnthropicProvider:
    async def reply(
        self, company: CompanyConfig, history: list[dict], message: str
    ) -> str:
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not configured")
        messages = [
            {"role": item["role"], "content": item["content"]} for item in history
        ]
        messages.append({"role": "user", "content": message})
        body = {
            "model": os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest"),
            "max_tokens": int(os.getenv("ANTHROPIC_MAX_TOKENS", "512")),
            "system": company.system_prompt,
            "messages": messages,
        }
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=body,
            )
            response.raise_for_status()
        content = response.json().get("content", [])
        text_parts = [
            item.get("text", "") for item in content if item.get("type") == "text"
        ]
        reply = "".join(text_parts).strip()
        if not reply:
            raise RuntimeError("Anthropic returned no text content")
        return reply
