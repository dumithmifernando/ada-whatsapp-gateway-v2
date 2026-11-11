# ADA WhatsApp BMP integration

## Configuration

Copy `.env.example` to `.env` and fill in `ADA_EMAIL`, `ADA_PASSWORD`,
`ADA_SENDER_NUMBER`, `ADA_WABA_ID`, and `ADA_WEBHOOK_SECRET`. `ADA_ENV` selects
the Singapore (`SG`) or Indonesia (`ID`) API and media base URLs. Credentials
are read only from environment variables; no credential belongs in source code.
The application validates these values during startup (test environments may
use mocks).

The webhook endpoint accepts `X-ADA-Webhook-Secret` and compares it in constant
time. Do not expose an unprotected endpoint publicly.

## Live smoke test

1. Start the gateway with a populated `.env`.
2. Confirm login by calling the admin `POST /api/admin/ada/waba-ids` endpoint.
3. Use the returned WABA information to confirm the configured WABA ID.
4. Message the configured sender number first from the destination phone, opening
   the WhatsApp 24-hour customer-service window.
5. Send a text to your own number through the authenticated message API.
6. Expose the webhook endpoint through an HTTPS tunnel and capture a
   `MessageStatus` event. Confirm the returned ADA message ID is present in the
   gateway message log and status progresses from sent to delivered/read.

Never paste credentials or tokens into smoke-test commands or logs.

## Current ADA documentation ambiguities

- The login response shape is not documented; the client supports common token
  locations and logs only a redacted response shape once.
- The failed-status event payload is undocumented; the raw payload is retained.
- Rate limits and retry guidance are not documented.
- Media retention and URL expiry are not documented.
- ADA documentation describes no webhook signing mechanism; the gateway uses
  its own secret header/path protection.
