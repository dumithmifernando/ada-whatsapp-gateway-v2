from app.services.project_forwarder import normalize_ada_payload
from app.models.entities import Project


def test_normalize_ada_payload_maps_message_fields():
    payload = {
        "eventType": "Message",
        "accountNo": "94710000001",
        "accountName": "Test Number",
        "fromNo": "94771234567",
        "fromName": "Test Customer",
        "type": "text",
        "text": "check my bill",
        "timestamp": "2026-10-20T00:00:00+00:00",
        "data": {"id": "ada-message-1"},
    }

    normalized = normalize_ada_payload(
        payload,
        Project(id=7, code="billing-test", name="Billing Test App"),
    )

    assert normalized == {
        "channel": "whatsapp",
        "project_id": 7,
        "project_code": "billing-test",
        "project_name": "Billing Test App",
        "company_name": "Billing Test App",
        "event_type": "Message",
        "business_number": "94710000001",
        "business_name": "Test Number",
        "customer_number": "94771234567",
        "sender_phone": "94771234567",
        "conversation_key": "7:94771234567",
        "customer_name": "Test Customer",
        "message_id": "ada-message-1",
        "idempotency_key": "ada-message-1",
        "timestamp": "2026-10-20T00:00:00+00:00",
        "message_type": "text",
        "text": "check my bill",
        "media_url": None,
        "media_mime": None,
        "file_name": None,
        "location": None,
        "contact_attached": None,
        "raw": payload,
    }