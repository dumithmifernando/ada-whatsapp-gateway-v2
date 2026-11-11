from fastapi import FastAPI, Header, HTTPException

app = FastAPI()

EXPECTED_SECRET = "billing-test-secret"

@app.post("/api/whatsapp/incoming")
async def incoming(payload: dict, x_gateway_secret: str | None = Header(default=None)):
    if x_gateway_secret != EXPECTED_SECRET:
        raise HTTPException(status_code=401, detail="Invalid gateway secret")

    # payload["message_type"], payload["text"], payload["media_url"], etc.
    print("Incoming WhatsApp event:", payload)
    return {"ok": True}
