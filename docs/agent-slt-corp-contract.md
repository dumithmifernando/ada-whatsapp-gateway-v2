# SLT Corp Agent Contract

This contract was discovered from the deployed web client at
`https://relay-ai-callcenter.duckdns.org/slt-corp` on 2026-11-04.

## Discovery results

| Probe | Result |
|---|---|
| `GET /slt-corp` | `200`, HTML browser client |
| `GET /slt-corp/docs` | `404` |
| `GET /slt-corp/openapi.json` | `404` |
| `GET /slt-corp/health` | `404` |
| `POST /slt-corp` | `405 Method Not Allowed` |
| `GET /v1/public/agents/slt-corp` | `200`, agent metadata JSON |
| `POST /v1/public/sessions` | `200`, creates a synchronous session |
| `POST /v1/public/sessions/{sessionId}/messages` | `200`, synchronous reply JSON |

The public API is hosted at `https://relay-ai-callcenter.duckdns.org`; the
`/slt-corp` path is the web UI route, not the message API route.

## Request contract

Create a conversation:

```http
POST /v1/public/sessions
Content-Type: application/json
```

```json
{"agentKey": "slt-corp"}
```

Send a message:

```http
POST /v1/public/sessions/{sessionId}/messages
Content-Type: application/json
```

```json
{
  "message": "hello",
  "formSubmission": null,
  "customerName": "Test User",
  "customerEmail": "test@example.com"
}
```

The browser client sends the same message shape and uses the returned
`sessionId` for all subsequent messages.

## Response contract

Session creation:

```json
{"sessionId": "uuid"}
```

Message response:

```json
{
  "messageId": "uuid",
  "message": "Thanks for reaching out...",
  "route": "general",
  "status": "completed",
  "uiAction": null
}
```

The gateway consumes `message` as the WhatsApp reply. `messageId`, `route`,
`status`, and `uiAction` are retained in the logged agent response.

## Authentication and timing

The discovered public endpoints accepted requests without an API key,
bearer token, or custom header. The deployed UI uses `Content-Type:
application/json` only. No callback endpoint was exposed by the UI; the
message flow is synchronous.

The gateway therefore supports an optional `AGENT_SLT_CORP_API_KEY`. When
configured, it sends `Authorization: Bearer <key>` to both endpoints. The
gateway timeout is controlled by `AGENT_TIMEOUT_SECONDS`, and retryable
timeouts and HTTP 5xx responses use bounded exponential backoff. Final
failure is recorded in the existing dead-letter table.

## Configuration discrepancy

`GET /v1/public/agents/slt-corp` currently returns metadata whose
`agentKey` and branding identify it as `abd-corp`. The gateway still uses
the requested `slt-corp` key because that is the configured project
identity, but this deployment discrepancy should be corrected by the agent
owner if the branding is expected to be SLT-specific.
