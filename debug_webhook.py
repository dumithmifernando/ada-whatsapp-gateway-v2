from fastapi.testclient import TestClient
from app.main import app

with TestClient(app) as client:
    r = client.post(
        "/webhooks/ada",
        content=open("payload.json", "rb").read(),
        headers={"Content-Type": "application/json",
                 "X-ADA-Webhook-Secret": "wrong"},
    )
    print(r.status_code, r.text)