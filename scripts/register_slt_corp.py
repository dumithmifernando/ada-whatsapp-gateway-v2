"""Register the SLT Corp agent and bind it to the configured ADA sender number."""

import os
import sys

import httpx


def main() -> int:
    gateway_url = os.getenv("GATEWAY_URL", "http://127.0.0.1:8000").rstrip("/")
    admin_key = os.getenv("ADMIN_API_KEY")
    agent_url = os.getenv("AGENT_SLT_CORP_URL")
    business_number = os.getenv("ADA_SENDER_NUMBER")
    gateway_secret = os.getenv("AGENT_SLT_CORP_GATEWAY_SECRET")
    if not admin_key or not agent_url or not business_number or not gateway_secret:
        print(
            "Set ADMIN_API_KEY, AGENT_SLT_CORP_URL, ADA_SENDER_NUMBER, "
            "and AGENT_SLT_CORP_GATEWAY_SECRET before running this script.",
            file=sys.stderr,
        )
        return 2

    headers = {"X-Admin-Key": admin_key}
    with httpx.Client(base_url=gateway_url, headers=headers, timeout=30) as client:
        project = client.post(
            "/api/admin/projects",
            json={
                "code": "slt-corp",
                "name": "SLT Support",
                "base_url": agent_url,
                "incoming_path": "/",
                "gateway_secret": gateway_secret,
                "enabled": True,
            },
        )
        if project.status_code not in {200, 201, 409}:
            project.raise_for_status()

        number = client.post(
            "/api/admin/numbers",
            json={
                "business_number": business_number,
                "display_name": "SLT WhatsApp",
                "enabled": True,
            },
        )
        if number.status_code not in {200, 201, 409}:
            number.raise_for_status()

        binding = client.post(
            "/api/admin/bindings",
            json={
                "project_code": "slt-corp",
                "business_number": business_number,
                "menu_label": "SLT Support",
                "menu_description": "SLT customer support",
                "route_keywords": ["slt", "support"],
                "menu_order": 10,
                "enabled": True,
            },
        )
        if binding.status_code not in {200, 201, 409}:
            binding.raise_for_status()

    print("SLT Corp project, number, and binding are registered or already present.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
