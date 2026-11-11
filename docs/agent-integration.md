# Agent integration and company onboarding

Each company is represented by one gateway project and should have one
dedicated ADA sender number. The gateway routes inbound messages by the
receiving ADA number; it does not use keywords or menus for dedicated agent
projects.

## 1. Onboard a company

Call the admin endpoint with the agent's HTTPS URL and ADA sender number:

```bash
curl -X POST "$GATEWAY_URL/api/admin/onboard" \
  -H "X-Admin-Key: $ADMIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "code": "billing",
    "name": "Billing Company",
    "agent_url": "https://billing-agent.example.com",
    "incoming_path": "/billing/inbound",
    "business_number": "94710000001",
    "display_name": "Billing WhatsApp",
    "enabled": true
  }'
```

The response contains `api_key` and `gateway_secret` once. Store them in the
company's secret manager immediately. They are not returned by project listing
or read endpoints.

The endpoint creates the project, creates the number if needed, and creates the
project-number binding. An enabled number already bound to another enabled
project is rejected.

For an existing registry, the equivalent separate flow is:

1. `POST /api/admin/projects`
2. `POST /api/admin/numbers`
3. `POST /api/admin/bindings`
4. `PATCH /api/admin/projects/{code}` to set the agent URL and secret

## 2. Configure the reference agent service

Run the separate service from the repository root:

```bash
AGENT_MOCK_MODE=true \
AGENT_COMPANIES_JSON='{
  "billing": {
    "gateway_secret": "stored-gateway-secret",
    "gateway_api_key": "stored-api-key",
    "gateway_project_code": "billing",
    "gateway_url": "https://gateway.example.com",
    "business_number": "94710000001",
    "system_prompt": "You are the billing support assistant.",
    "tools": [],
    "knowledge_source": "billing-faq"
  }
}' \
uvicorn agent_service.main:app --host 0.0.0.0 --port 8100
```

For Anthropic mode, set `AGENT_MOCK_MODE=false` and provide
`ANTHROPIC_API_KEY`. The service supports `ANTHROPIC_MODEL`,
`AGENT_LLM_TIMEOUT_SECONDS`, and `AGENT_MAX_HISTORY_TURNS`.

The service keeps recent conversation turns in memory keyed by
`(company_slug, sender_phone)`. Production deployments should replace this
state with durable storage if conversations must survive restarts.

## 3. Test inbound delivery

Send a representative payload to the agent route:

```bash
curl -X POST "https://billing-agent.example.com/billing/inbound" \
  -H "X-Gateway-Project: billing" \
  -H "X-Gateway-Secret: $BILLING_GATEWAY_SECRET" \
  -H "Idempotency-Key: test-message-1" \
  -H "Content-Type: application/json" \
  -d '{
    "channel": "whatsapp",
    "project_id": 12,
    "project_code": "billing",
    "project_name": "Billing Company",
    "company_name": "Billing Company",
    "business_number": "94710000001",
    "customer_number": "94771234567",
    "sender_phone": "94771234567",
    "conversation_key": "12:94771234567",
    "message_id": "test-message-1",
    "idempotency_key": "test-message-1",
    "timestamp": "2026-10-20T00:00:00+00:00",
    "message_type": "text",
    "text": "hello"
  }'
```

Repeat the request with the same `message_id`; the agent returns
`{"accepted": true, "duplicate": true}` and does not process it again.

## 4. Test an outbound reply

```bash
curl -X POST "$GATEWAY_URL/api/messages/text" \
  -H "X-Project-Code: billing" \
  -H "X-Project-Key: $BILLING_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "to_number": "94771234567",
    "from_number": "94710000001",
    "text": "Your request is being processed."
  }'
```

The gateway rejects a sender number belonging to another project with `403`.
Outside the 24-hour service window, free-form text receives `409` with
`SESSION_EXPIRED`; use `/api/messages/template` instead.

The keyword configured by `AGENT_HUMAN_HANDOFF_KEYWORD` (default `human`)
stops automated replies and flags the conversation for human handling.
