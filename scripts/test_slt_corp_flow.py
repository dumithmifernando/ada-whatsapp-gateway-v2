"""Post a sample Cloud API webhook to a local gateway in dry-run mode by default."""

import json
import os

import httpx


PAYLOAD = {
    "object": "whatsapp_business_account",
    "entry": [
        {
            "changes": [
                {
                    "value": {
                        "metadata": {"display_phone_number": "15553749590"},
                        "contacts": [
                            {"wa_id": "15551234567", "profile": {"name": "Test Customer"}}
                        ],
                        "messages": [
                            {
                                "from": "15551234567",
                                "id": "manual-slt-corp-message-1",
                                "timestamp": "1762275600",
                                "type": "text",
                                "text": {"body": "Hello SLT Support"},
                            }
                        ],
                    }
                }
            ]
        }
    ],
}


def main() -> int:
    if os.getenv("DRY_RUN", "1").lower() not in {"0", "false", "no"}:
        print(json.dumps(PAYLOAD, indent=2))
        print("\nDry run only. Set DRY_RUN=0 to post to the local gateway.")
        return 0

    gateway_url = os.getenv("GATEWAY_URL", "http://127.0.0.1:8000").rstrip("/")
    secret = os.getenv("ADA_WEBHOOK_SECRET")
    if not secret:
        raise SystemExit("Set ADA_WEBHOOK_SECRET when DRY_RUN=0.")
    response = httpx.post(
        f"{gateway_url}/webhooks/ada",
        headers={"X-ADA-Webhook-Secret": secret},
        json=PAYLOAD,
        timeout=60,
    )
    print(f"Gateway status: {response.status_code}")
    print(response.text)
    return 0 if response.is_success else 1


if __name__ == "__main__":
    raise SystemExit(main())
