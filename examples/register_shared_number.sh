#!/usr/bin/env bash
set -e

GATEWAY=http://localhost:8000
ADMIN_KEY=replace-admin-key

# Create two projects.
curl -s -X POST "$GATEWAY/api/admin/projects" \
  -H "X-Admin-Key: $ADMIN_KEY" -H "Content-Type: application/json" \
  -d '{"code":"billing","name":"Billing App","base_url":"http://localhost:8001","api_key":"billing-secret"}'

curl -s -X POST "$GATEWAY/api/admin/projects" \
  -H "X-Admin-Key: $ADMIN_KEY" -H "Content-Type: application/json" \
  -d '{"code":"faults","name":"Fault App","base_url":"http://localhost:8002","api_key":"fault-secret"}'

# Register one shared business number.
curl -s -X POST "$GATEWAY/api/admin/numbers" \
  -H "X-Admin-Key: $ADMIN_KEY" -H "Content-Type: application/json" \
  -d '{"business_number":"94710000001","display_name":"SLT Services"}'

# Bind both projects to the same number with menu labels + keywords.
curl -s -X POST "$GATEWAY/api/admin/bindings" \
  -H "X-Admin-Key: $ADMIN_KEY" -H "Content-Type: application/json" \
  -d '{"project_code":"billing","business_number":"94710000001","menu_label":"Billing","menu_description":"Bills and payments","route_keywords":["bill","billing","payment"],"menu_order":1}'

curl -s -X POST "$GATEWAY/api/admin/bindings" \
  -H "X-Admin-Key: $ADMIN_KEY" -H "Content-Type: application/json" \
  -d '{"project_code":"faults","business_number":"94710000001","menu_label":"Faults","menu_description":"Report or check a fault","route_keywords":["fault","faults","report fault"],"menu_order":2}'
