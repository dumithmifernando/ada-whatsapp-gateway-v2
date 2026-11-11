# ADA WhatsApp Gateway v2

This version replaces hard-coded `Project A / Project B` routing with:

- a **database-backed Project Registry**
- a **WhatsApp Number Registry**
- **many-to-many project ↔ WhatsApp-number bindings**
- a **Session Manager** for several applications sharing one WhatsApp number
- project-specific authentication for outbound calls
- ADA token caching and automatic refresh
- template, text, list, button, media and multiple-message send APIs
- ADA inbound webhook handling
- sent / delivered / read / failed status handling
- message logging
- automatic service menu for shared WhatsApp numbers

## Architecture

```text
                              ADA
                               |
                         /webhooks/ada
                               |
                               v
                 +---------------------------+
                 |     WhatsApp Gateway      |
                 |---------------------------|
                 | ADA Client / Token Cache  |
                 | Project Registry          |
                 | Number Registry           |
                 | Binding Registry          |
                 | Session Manager           |
                 | Shared-Number Router      |
                 | Message APIs              |
                 | Delivery Status / Logs    |
                 +-------------+-------------+
                               |
             +-----------------+------------------+
             |                 |                  |
             v                 v                  v
         Project A         Project B          Project N
```

## Shared-number routing

If only one enabled project is bound to a WhatsApp business number, inbound messages are sent directly to that project.

If multiple enabled projects share the same business number:

1. `menu`, `main menu`, `home`, `start`, or `services` closes the current session and displays the service menu.
2. An active, non-expired session routes the message to its active project.
3. With no active session, the gateway checks the incoming text against:
   - the project's `menu_label`
   - the `project_code`
   - configured `route_keywords`
4. If a match is found, the gateway activates that project session and forwards the message.
5. If there is no match, the gateway sends an ADA WhatsApp list message showing the available projects/services.
6. Sessions expire automatically after `DEFAULT_SESSION_TTL_MINUTES`.

> The service-menu list is intentionally limited to the first 10 enabled bindings because the supplied ADA API guide states that list messages support up to 10 options.

## Quick start

```bash
cp .env.example .env
# edit .env

python -m venv .venv
source .venv/bin/activate
# Windows: .venv\Scripts\activate

pip install -r requirements.txt
python run.py
```

Swagger:

```text
http://localhost:8000/docs
```

## 1. Register a project

```bash
curl -X POST http://localhost:8000/api/admin/projects   -H "X-Admin-Key: replace-admin-key"   -H "Content-Type: application/json"   -d '{
    "code": "billing",
    "name": "Billing App",
    "base_url": "http://localhost:8001",
    "incoming_path": "/api/whatsapp/incoming",
    "api_key": "billing-secret",
    "enabled": true
  }'
```

## 2. Register a WhatsApp number

## 10. Database migrations

The gateway runs Alembic migrations during startup. Fresh databases are upgraded to
the latest revision automatically, and existing development databases created by the
older `create_all` bootstrap are stamped at the initial revision after their baseline
tables are verified.

Run migrations manually with:

```bash
alembic upgrade head
```

Create a new schema change with:

```bash
alembic revision -m "describe the schema change"
```

Do not edit an applied migration. Add a new revision for future tables such as status
events, dead-letter records, or hashed project keys.

```bash
  ## 11. Important implementation notes
    "business_number": "94710000001",
    "display_name": "SLT Services",
    "enabled": true
  }'
```

## 3. Bind a project to the number

```bash
curl -X POST http://localhost:8000/api/admin/bindings   -H "X-Admin-Key: replace-admin-key"   -H "Content-Type: application/json"   -d '{
    "project_code": "billing",
    "business_number": "94710000001",
    "menu_label": "Billing",
    "menu_description": "Bills and payments",
    "route_keywords": ["bill", "billing", "payment"],
    "menu_order": 1
  }'
```

Repeat the binding for other applications that share the same WhatsApp number.

## 4. Required endpoint in every project

Each downstream application exposes:

```text
POST /api/whatsapp/incoming
```

The gateway forwards a normalized payload:

```json
{
  "channel": "whatsapp",
  "project_code": "billing",
  "event_type": "Message",
  "business_number": "94710000001",
  "business_name": "SLT Services",
  "customer_number": "94771234567",
  "customer_name": "Customer",
  "message_id": "ada-message-id",
  "message_type": "text",
  "text": "check my bill",
  "media_url": null,
  "media_mime": null,
  "file_name": null,
  "location": null,
  "contact_attached": null,
  "raw": {}
}
```

When a project has an `api_key`, the gateway forwards it in:

```text
X-Gateway-Secret: <project.api_key>
X-Gateway-Project: <project.code>
```

## 5. Outbound messaging from a project

The project authenticates with:

```text
X-Project-Code: billing
X-Project-Key: billing-secret
```

### Text

```bash
curl -X POST http://localhost:8000/api/messages/text   -H "X-Project-Code: billing"   -H "X-Project-Key: billing-secret"   -H "Content-Type: application/json"   -d '{
    "to_number":"94771234567",
    "text":"Your bill is ready."
  }'
```

If the project is bound to only one WhatsApp number, `from_number` is not needed.

If the project is bound to several WhatsApp numbers, include:

```json
"from_number": "94710000001"
```

The gateway verifies that the project is actually bound to that number.

## 6. Session APIs

Admin can explicitly activate a session:

```bash
curl -X POST http://localhost:8000/api/admin/sessions/activate   -H "X-Admin-Key: replace-admin-key"   -H "Content-Type: application/json"   -d '{
    "business_number":"94710000001",
    "customer_number":"94771234567",
    "project_code":"billing",
    "ttl_minutes":30,
    "context":{"source":"admin"}
  }'
```

End:

```bash
curl -X POST http://localhost:8000/api/admin/sessions/end   -H "X-Admin-Key: replace-admin-key"   -H "Content-Type: application/json"   -d '{
    "business_number":"94710000001",
    "customer_number":"94771234567"
  }'
```

Check:

```text
GET /api/admin/sessions/active?business_number=94710000001&customer_number=94771234567
```

## 7. How the user switches applications on one number

Example:

```text
Customer: Hi

Gateway:
Please select the service you want to continue with.
[ Billing ]
[ Faults ]
[ Appointments ]

Customer selects: Billing

Gateway:
Session:
business_number = 94710000001
customer_number = 94771234567
active_project = billing
expires = now + 30 min

Next messages -> Billing App

Customer: menu

Gateway:
- closes Billing session
- displays service menu again
```

## 8. Existing ADA functions retained

The gateway still supports:

```text
POST /api/messages/template
POST /api/messages/text
POST /api/messages/list
POST /api/messages/button
POST /api/messages/media
POST /api/messages/multiple

GET /api/messages/{message_id}/status
POST /webhooks/ada
GET /api/admin/ada/waba-ids
```

## 9. Production database

Development defaults to SQLite:

```env
DATABASE_URL=sqlite+aiosqlite:///./gateway.db
```

For production use PostgreSQL:

```env
DATABASE_URL=postgresql+asyncpg://gateway:password@db:5432/whatsapp_gateway
```

A PostgreSQL Docker Compose example is included.

## 10. Important implementation notes

- The ADA guide supplied for this project says its API authorization token expires every hour. The gateway caches it and refreshes before expiry.
- The guide documents incoming messages and `MessageStatus` webhooks; this gateway consumes those structures.
- The ADA guide does not show the complete successful login response body. `token_manager.py` supports common token response layouts; inspect your real ADA response on the first integration test and adjust `_extract_token()` if required.
- In production, store project secrets in a secret manager or encrypted column rather than plaintext database fields.
- Add provider-specific webhook verification/IP allowlisting if ADA supplies an official validation mechanism for your tenant.

## 12. Operations

The gateway exposes:

```text
GET /health/live   # process liveness
GET /health/ready  # database readiness
GET /metrics       # Prometheus metrics
```

Set `RATE_LIMIT_REQUESTS` and `RATE_LIMIT_WINDOW_SECONDS` to enable the development
in-process rate limiter. It is disabled by default and should be replaced with a
shared proxy or gateway limiter when running multiple instances.

For direct Uvicorn TLS, set `SSL_CERTFILE` and `SSL_KEYFILE`. In production, HTTPS
termination at a reverse proxy or load balancer is preferred.

The downstream project payload and authentication contract is documented in
`docs/downstream-contract.md`.

## SLT Corp AI agent

The gateway can route the shared WhatsApp number to the registered `slt-corp`
project and synchronously return replies from the external Customer Care
agent. The verified external API contract is in
`docs/agent-slt-corp-contract.md`.

Configure these values without committing secrets:

```text
AGENT_SLT_CORP_URL=https://relay-ai-callcenter.duckdns.org/slt-corp
AGENT_SLT_CORP_API_KEY=
AGENT_SLT_CORP_KEY=slt-corp
AGENT_TIMEOUT_SECONDS=30
```

The adapter sends customer phone, business number, gateway session ID,
message ID, timestamp, and text to the agent. It persists the agent session
ID, retries transient failures, records final failures in the dead-letter
table, and sends agent replies through ADA. `scripts/register_slt_corp.py`
registers the project and binds it to `ADA_SENDER_NUMBER`; provide
`ADMIN_API_KEY` and a generated `AGENT_SLT_CORP_GATEWAY_SECRET` when running
it against a live gateway.

## Voice messages

Voice notes can be transcribed and sent through the same existing text
pipeline. Enable the feature with:

```text
VOICE_ENABLED=true
VOICE_PROVIDER=google
GOOGLE_APPLICATION_CREDENTIALS=C:\path\to\service-account.json
VOICE_LANGUAGE_CODES=en-US,si-LK,ta-LK
VOICE_REPLY_MODE=text
VOICE_TTS_FORMAT=ogg
VOICE_TTS_MAX_CHARS=1000
VOICE_MAX_BYTES=10485760
VOICE_MAX_SECONDS=120
VOICE_TIMEOUT_SECONDS=45
VOICE_MEDIA_TTL_SECONDS=300
PUBLIC_BASE_URL=https://your-public-gateway.example
VOICE_HOSTING=self
```

Google STT receives WhatsApp OGG/Opus audio directly when possible. Audio
attachments are treated as voice whenever their base MIME type starts with
`audio/`, including audio documents such as `audio/mpeg`.

Reply modes:

- `text`: transcript is routed normally and the agent reply is sent as text.
- `voice`: the reply is synthesized, hosted at a short-lived public URL, and
  sent as an ADA audio message; failures fall back to text.
- `both`: ADA's multiple-message API sends text first and audio second; if
  audio preparation fails, text is sent alone.

Media is downloaded with the ADA bearer token first and retried without it
only for `401` or `403`. Configure `PUBLIC_BASE_URL` to a publicly reachable
HTTPS URL for self-hosted TTS audio. The local dry-run script prints a sample
voice webhook without requiring ADA credentials:

```powershell
.\.venv\Scripts\python.exe scripts\test_voice_flow.py --audio sample.ogg
```

To post it to a running local gateway, set `ADA_WEBHOOK_SECRET` and add
`--post`. Voice webhooks are acknowledged immediately and processed in the
background; duplicate message IDs are ignored before transcription.
# Provider APIs

Numbers configured with `provider=sprout` expose provider-backed template and
calling operations through the authenticated Internal and Reseller APIs:

- `/v1/internal/text/templates` and `/v1/reseller/text/templates`
- `/v1/internal/voice/settings`, `/permissions`, `/permission-request`, and `/calls`
- `/v1/reseller/voice/settings`, `/permissions`, `/permission-request`, and `/calls`

Reseller requests are restricted to numbers bound to projects owned by the
authenticated reseller. Sprout provider keys and webhook secrets are encrypted
with `FIELD_ENCRYPTION_KEY` and are never returned by the admin APIs.

The admin helper `GET /api/admin/numbers/{number_id}/sprout-webhook` returns the
registration URL. Set `PUBLIC_BASE_URL` to the gateway HTTPS origin so the
returned URL is `https://<gateway-host>/webhooks/sprout/{number_id}`.
