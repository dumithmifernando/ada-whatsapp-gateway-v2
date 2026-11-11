from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class CompanyConfig:
    slug: str
    gateway_secret: str
    gateway_api_key: str
    gateway_project_code: str
    gateway_url: str
    business_number: str
    system_prompt: str = ""
    tools: list[dict] = field(default_factory=list)
    knowledge_source: str | None = None


def load_company_configs() -> dict[str, CompanyConfig]:
    raw = os.getenv("AGENT_COMPANIES_JSON", "{}")
    values = json.loads(raw)
    return {
        slug: CompanyConfig(
            slug=slug,
            gateway_secret=value["gateway_secret"],
            gateway_api_key=value["gateway_api_key"],
            gateway_project_code=value.get("gateway_project_code", slug),
            gateway_url=value["gateway_url"].rstrip("/"),
            business_number=value["business_number"],
            system_prompt=value.get("system_prompt", ""),
            tools=value.get("tools", []),
            knowledge_source=value.get("knowledge_source"),
        )
        for slug, value in values.items()
    }


def mock_mode() -> bool:
    return os.getenv("AGENT_MOCK_MODE", "false").casefold() == "true"


def max_history_turns() -> int:
    return max(1, int(os.getenv("AGENT_MAX_HISTORY_TURNS", "20")))


def request_timeout_seconds() -> float:
    return max(1.0, float(os.getenv("AGENT_LLM_TIMEOUT_SECONDS", "15")))


def handoff_keyword() -> str:
    return os.getenv("AGENT_HUMAN_HANDOFF_KEYWORD", "human").casefold()
