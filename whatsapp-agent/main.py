"""
Simple WhatsApp AI agent.

Flow:  Customer -> WhatsApp -> your Gateway v2 -> POST /webhook/{project_code} (this service)
       -> Gemini (Vertex AI, authenticated with the service account) -> reply
       -> returned in the HTTP response AND/OR sent back through the gateway send API.
"""
import hmac
import logging
import os
import time
from collections import OrderedDict, defaultdict, deque

import httpx
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException
from google import genai
from google.genai import types
from google.oauth2 import service_account

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("agent")

# ---------- Config ----------
SA_FILE = os.environ["GOOGLE_SERVICE_ACCOUNT_FILE"]          # path to the JSON key (NOT committed to git)
GCP_LOCATION = os.getenv("GCP_LOCATION", "us-central1")
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GATEWAY_SECRET = os.getenv("GATEWAY_SECRET", "")             # the downstream gateway_secret
GATEWAY_SEND_URL = os.getenv("GATEWAY_SEND_URL", "")         # e.g. http://localhost:8000/api/messages/send
GATEWAY_API_KEY = os.getenv("GATEWAY_API_KEY", "")
MAX_TURNS = 10                                               # remembered turns per customer
HISTORY_TTL = 60 * 60                                        # forget a chat after 1 hour of silence

# One entry per company / project code. Move to a DB or JSON file later.
COMPANIES = {
    "default": {
        "name": "Demo Company",
        "prompt": (
            "You are a friendly customer-support assistant for {name} on WhatsApp. "
            "Keep replies short (1-3 sentences), plain text, no markdown. "
            "If you don't know something or the customer is upset, say a human agent "
            "will follow up. Never invent prices, order status or policies."
        ),
    },
    "billing": {
        "name": "SLT Billing",
        "prompt": "You are a billing support assistant for {name}. Be brief and polite. Never invent amounts.",
    },
}

# ---------- Gemini client (service account auth) ----------
creds = service_account.Credentials.from_service_account_file(
    SA_FILE, scopes=["https://www.googleapis.com/auth/cloud-platform"]
)
client = genai.Client(
    vertexai=True,
    project=creds.project_id,
    location=GCP_LOCATION,
    credentials=creds,
)

# ---------- In-memory chat history (swap for Redis/DB in production) ----------
history: dict[tuple[str, str], deque] = defaultdict(lambda: deque(maxlen=MAX_TURNS * 2))
last_seen: dict[tuple[str, str], float] = {}
seen_ids: OrderedDict[str, float] = OrderedDict()  # dedupe gateway retries (Idempotency-Key / message_id)

app = FastAPI(title="WhatsApp AI Agent")


def extract(payload: dict) -> tuple[str | None, str | None, str | None]:
    """Pull (customer_number, text, message_id) from the gateway payload.
    Adjust the key names here to match your downstream-contract.md."""
    msg = payload.get("message") if isinstance(payload.get("message"), dict) else {}
    customer = payload.get("customer_number") or payload.get("from") or msg.get("from")
    text = payload.get("text") or payload.get("body") or msg.get("text") or msg.get("body")
    if isinstance(text, dict):  # WhatsApp Cloud style: {"text": {"body": "..."}}
        text = text.get("body")
    msg_id = payload.get("message_id") or payload.get("id") or msg.get("id")
    return customer, text, msg_id


async def ask_gemini(project: str, customer: str, user_text: str) -> str:
    cfg = COMPANIES.get(project) or COMPANIES["default"]
    key = (project, customer)

    if time.time() - last_seen.get(key, 0) > HISTORY_TTL:
        history[key].clear()
    last_seen[key] = time.time()

    history[key].append(types.Content(role="user", parts=[types.Part(text=user_text)]))
    try:
        resp = await client.aio.models.generate_content(
            model=MODEL,
            contents=list(history[key]),
            config=types.GenerateContentConfig(
                system_instruction=cfg["prompt"].format(name=cfg["name"]),
                temperature=0.4,
                max_output_tokens=400,
            ),
        )
        reply = (resp.text or "").strip() or "Sorry, I couldn't process that. A team member will get back to you."
    except Exception:
        log.exception("Gemini call failed")
        history[key].pop()  # don't keep the unanswered turn
        return "Sorry, I'm having trouble right now. Please try again shortly."

    history[key].append(types.Content(role="model", parts=[types.Part(text=reply)]))
    return reply


async def send_via_gateway(project: str, customer: str, text: str, business_number: str | None) -> None:
    """Send the reply to the customer through the gateway: POST /api/messages/text.
    Auth = X-Project-Code + X-Project-Key. Body field names follow TextRequest
    (from_number / to_number / text) - verify against your schema in /docs."""
    if not GATEWAY_SEND_URL:
        log.warning("GATEWAY_SEND_URL not set; reply not sent to customer")
        return
    body = {"to_number": customer, "text": text}
    if business_number:
        body["from_number"] = business_number  # needed when the gateway serves a shared number
    async with httpx.AsyncClient(timeout=15) as http:
        r = await http.post(
            GATEWAY_SEND_URL,
            headers={"X-Project-Code": project, "X-Project-Key": GATEWAY_API_KEY},
            json=body,
        )
        if r.status_code >= 400:
            log.error("Gateway send failed %s: %s", r.status_code, r.text[:300])
        else:
            log.info("Reply sent to %s via gateway (%s)", customer, r.status_code)


@app.post("/webhook/{project_code}")
async def webhook(
    project_code: str,
    payload: dict,
    background: BackgroundTasks,
    x_gateway_secret: str = Header(default=""),
):
    if GATEWAY_SECRET and not hmac.compare_digest(x_gateway_secret, GATEWAY_SECRET):
        raise HTTPException(status_code=401, detail="bad secret")

    log.info("RAW payload from gateway: %s", payload)  # remove once field names are confirmed
    customer, text, msg_id = extract(payload)
    if not customer or not text:
        return {"status": "ignored"}  # delivery receipts, media, etc.

    if msg_id:
        if msg_id in seen_ids:
            return {"status": "duplicate"}  # gateway retried; don't reply twice
        seen_ids[msg_id] = time.time()
        while len(seen_ids) > 2000:
            seen_ids.popitem(last=False)

    log.info("[%s] %s: %s", project_code, customer, text[:80])
    reply = await ask_gemini(project_code, customer, text)
    business_number = payload.get("business_number")
    background.add_task(send_via_gateway, project_code, customer, reply, business_number)
    return {"status": "ok", "reply": reply, "to": customer, "in_reply_to": msg_id}


@app.post("/chat-test")
async def chat_test(body: dict):
    """Quick local test without the gateway: {"project":"default","customer":"94771234567","text":"hi"}"""
    reply = await ask_gemini(body.get("project", "default"), body.get("customer", "test"), body["text"])
    return {"reply": reply}


@app.get("/")
@app.get("/health")
async def health():
    # The gateway's project health check does GET <base_url>/, so "/" must return < 400.
    return {"status": "ok"}