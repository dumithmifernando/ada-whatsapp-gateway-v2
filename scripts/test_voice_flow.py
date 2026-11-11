"""Exercise the voice webhook with a local audio file and optional gateway post."""

import argparse
import json
import os
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", default="sample.ogg")
    parser.add_argument("--post", action="store_true")
    args = parser.parse_args()
    audio_path = Path(args.audio).resolve()
    if not audio_path.exists():
        raise SystemExit(f"Audio file not found: {audio_path}")

    handler = lambda *values, **kwargs: SimpleHTTPRequestHandler(
        *values, directory=str(audio_path.parent), **kwargs
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    media_url = f"http://127.0.0.1:{server.server_port}/{audio_path.name}"
    payload = {
        "eventType": "Message",
        "type": "voice",
        "text": "",
        "fromNo": "94771234567",
        "fromName": "Voice Test",
        "accountNo": "94710000001",
        "accountName": "Test Number",
        "platform": "WA",
        "fileName": audio_path.name,
        "mediaMIME": "audio/ogg; codecs=opus",
        "mediaURL": media_url,
        "data": {
            "id": "manual-voice-message-1",
            "custNo": "94771234567",
            "type": "voice",
            "text": "",
            "timestamp": "1719478124",
        },
    }
    try:
        if not args.post:
            print(json.dumps(payload, indent=2))
            print("\nDry run: no gateway or ADA request was made.")
            return 0
        gateway_url = os.getenv("GATEWAY_URL", "http://127.0.0.1:8000").rstrip("/")
        secret = os.getenv("ADA_WEBHOOK_SECRET")
        if not secret:
            raise SystemExit("Set ADA_WEBHOOK_SECRET when using --post.")
        response = httpx.post(
            f"{gateway_url}/webhooks/ada",
            headers={"X-ADA-Webhook-Secret": secret},
            json=payload,
            timeout=30,
        )
        print(f"Gateway status: {response.status_code}")
        print(response.text)
        return 0 if response.is_success else 1
    finally:
        server.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
