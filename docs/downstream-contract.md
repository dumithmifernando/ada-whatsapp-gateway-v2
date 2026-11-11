# Downstream Agent Contract

Every registered agent project exposes its configured `incoming_path`. The
reference agent service uses:

```text
POST /{company_slug}/inbound
```

The gateway sends these headers:

```text
X-Gateway-Project: <project.code>
X-Gateway-Secret: <project.gateway_secret>
Idempotency-Key: <ADA message_id>
Content-Type: application/json
```

Tenant-scoped API requests use the following headers:

```text
X-Project-Code: <project.code>
X-Project-Key: <PBKDF2 project API key>
X-Tenant-Type: internal | reseller
```

The gateway derives the tenant type and reseller ownership from the
authenticated key record; `X-Tenant-Type` is informational and is never
trusted for authorization. Internal routes require `internal:text` or
`internal:voice`. Reseller routes require `reseller:text` or
`reseller:voice`, and every reseller query is constrained to the authenticated
reseller ID.

The secret is unique to the project. The agent must validate
`X-Gateway-Project`, `X-Gateway-Secret`, and the company route before processing.
The gateway never logs or returns the secret after onboarding.

## Payload

The JSON body is normalized from the ADA webhook:

```json
{
  "channel": "whatsapp",
  "project_id": 12,
  "project_code": "billing",
  "project_name": "Billing Company",
  "company_name": "Billing Company",
  "event_type": "Message",
  "business_number": "94710000001",
  "business_name": "Billing",
  "customer_number": "94771234567",
  "sender_phone": "94771234567",
  "conversation_key": "12:94771234567",
  "customer_name": "Customer",
  "message_id": "ada-message-id",
  "idempotency_key": "ada-message-id",
  "timestamp": "2026-10-20T00:00:00+00:00",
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

`conversation_key` is stable for a project and sender:
`<project_id>:<sender_phone>`. Agents should use it as the history key.
`raw` contains the original ADA payload for project-specific fields.

Voice messages preserve the existing fields and add these backward-compatible
fields after transcription:

```json
{
  "input_type": "voice",
  "transcript": "check my bill",
  "transcript_language": "en-US"
}
```

The original audio remains available to downstream consumers through the
existing `media_url`, `media_mime`, and `file_name` fields. `message_type` is
`voice` for ADA `audio` messages and audio documents. Voice APIs process
WhatsApp voice notes only; live calling is not supported.

The complete voice payload shape is:

```json
{
  "channel": "whatsapp",
  "message_type": "voice",
  "input_type": "voice",
  "media_url": "https://ada.example/media/123",
  "media_mime": "audio/ogg",
  "file_name": "voice.ogg",
  "transcript": "check my bill",
  "transcript_language": "en-US",
  "text": "check my bill",
  "message_id": "ada-message-id",
  "idempotency_key": "ada-message-id"
}
```

`media_url` is a reference to the original ADA audio. The gateway downloads
it with the ADA bearer token and retries without authentication only when ADA
returns `401` or `403`. Raw audio and tokens are never included in logs.

## Reseller webhook signatures

Each reseller has a separate `webhook_secret`. When the gateway delivers a
registered downstream callback, it signs the exact UTF-8 request body with
HMAC-SHA256 and sends:

```text
X-Webhook-Signature: sha256=<hex digest>
X-Webhook-Tenant: reseller
X-Webhook-Reseller-ID: <reseller id>
```

The signature is calculated as:

```text
sha256=hmac_sha256(reseller_webhook_secret, raw_request_body)
```

Consumers must verify the signature against the raw body before parsing JSON,
use constant-time comparison, reject missing or malformed signatures, and
prevent replay by checking the callback event ID/timestamp. Secrets are
rotated administratively and are never returned by usage or webhook-list
responses.

The transcript is passed through the same session, routing, and agent adapter
path as a typed text message. Voice processing is serialized per customer so
messages cannot overtake one another.

`message_id` and `idempotency_key` are the ADA message ID. Agents must dedupe
repeated deliveries using this value.

## Sprout calling events

Sprout calling and permission events use the same signed downstream delivery
headers and retry contract. Their `event_type` is one of:

- `call.connect` - a user-initiated call that must be handled immediately.
- `call.answer` - the SDP answer for a business-initiated call.
- `call.status` - a call status such as `RINGING`, `ACCEPTED`, or `REJECTED`.
- `call.terminate` - the terminal call event, including duration and errors.
- `call.permission` - an accepted or rejected call-permission reply.

For these events, `message_id` and `idempotency_key` contain the Sprout event
identifier. `customer_number` and `sender_phone` use the available WhatsApp
number or WhatsApp user identifier; `raw` contains the provider event.

## Failure behavior

- `2xx`: the gateway reports the message as accepted/forwarded.
- `4xx`: the gateway does not retry non-transient client errors.
- `408`, `429`, and `5xx`: the gateway retries up to three total attempts.
- Network and timeout errors: the gateway retries up to three total attempts.
- After the final failure, the gateway stores a pending dead-letter record.

Agent processing should be asynchronous: authenticate and return `200`
immediately, then process the event in a background task.

## Agent replies

Agents send replies through the gateway using the project API key:

```text
POST /api/messages/text
X-Project-Code: <project.code>
X-Project-Key: <project API key>
Content-Type: application/json
```

The `from_number`, when supplied, must be a number bound to that project. The
gateway returns `403` for another project's number. Free-form text outside the
24-hour customer-service window returns `409` with code `SESSION_EXPIRED`;
agents should send a template instead.

## SLT Corp synchronous adapter

The registered `slt-corp` project is handled by the built-in adapter rather
than the generic downstream forwarding contract. Its verified external
contract is documented in [agent-slt-corp-contract.md](./agent-slt-corp-contract.md).
The adapter:

1. creates one external public session per gateway conversation and stores the
   returned session ID in `conversation_sessions.context_json`;
2. posts the normalized customer message to the external session;
3. retries timeouts, network errors, `408`, `429`, and `5xx` responses three
   times with backoff;
4. sends the synchronous `message` response through ADA and logs each reply;
5. sends a fallback reply and records a dead letter after a final agent
   failure.

```mermaid
sequenceDiagram
    participant C as Customer
    participant A as ADA
    participant G as Gateway
    participant S as SLT Agent
    C->>A: WhatsApp message
    A->>G: Cloud/ADA webhook
    G->>G: Dedupe and resolve session
    G->>S: Create/reuse session and POST message
    S-->>G: Synchronous JSON reply
    G->>A: Send reply text
    A-->>C: WhatsApp reply
```
