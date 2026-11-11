"""
Adapter: WhatsApp Cloud API style webhook payload  ->  ADA flat payload.

The gateway's normalize_ada_payload() reads ADA-style keys
(accountNo, fromNo, fromName, type, text, data.id, data.custNo, ...).
The real inbound message arrives as entry[].changes[].value.messages[],
so without this adapter customer_number and text come out as None.

Save as: app/services/meta_adapter.py
"""


def is_cloud_api_payload(payload: dict) -> bool:
    return (
        isinstance(payload, dict)
        and payload.get("object") == "whatsapp_business_account"
        and isinstance(payload.get("entry"), list)
    )


def _message_text(msg: dict) -> str | None:
    mtype = msg.get("type")
    if mtype == "text":
        return (msg.get("text") or {}).get("body")
    if mtype == "interactive":
        inter = msg.get("interactive") or {}
        reply = inter.get("list_reply") or inter.get("button_reply") or {}
        return reply.get("title")
    if mtype == "button":
        return (msg.get("button") or {}).get("text")
    # image / video / document captions
    media = msg.get(mtype) if isinstance(msg.get(mtype), dict) else {}
    return media.get("caption")


def cloud_api_to_ada(payload: dict) -> list[dict]:
    """Return one ADA-shaped dict per inbound customer message.
    Delivery-status entries (value.statuses) are skipped: they carry no messages."""
    out: list[dict] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value") or {}
            meta = value.get("metadata") or {}
            names = {
                c.get("wa_id"): (c.get("profile") or {}).get("name")
                for c in value.get("contacts", [])
            }
            for msg in value.get("messages", []):
                customer = msg.get("from")
                text = _message_text(msg)
                inter = (msg.get("interactive") or {})
                reply = inter.get("list_reply") or inter.get("button_reply") or {}
                out.append(
                    {
                        "accountNo": meta.get("display_phone_number"),  # e.g. 15553749590
                        "fromNo": customer,
                        "fromName": names.get(customer),
                        "type": msg.get("type"),
                        "text": text,
                        "timestamp": msg.get("timestamp"),
                        "interactiveId": reply.get("id"),  # menu/button selection id, if any
                        "data": {
                            "id": msg.get("id"),
                            "custNo": customer,
                            "custName": names.get(customer),
                            "text": text,
                            "type": msg.get("type"),
                            "timestamp": msg.get("timestamp"),
                        },
                        "cloudApiRaw": msg,
                    }
                )
    return out


def cloud_api_statuses(payload: dict) -> list[dict]:
    """Convert delivery-status entries (value.statuses) into ADA 'MessageStatus' events."""
    out: list[dict] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for st in (change.get("value") or {}).get("statuses", []):
                out.append(
                    {
                        "eventType": "MessageStatus",
                        "data": {"id": st.get("id"), "status": st.get("status")},
                        "cloudApiRaw": st,
                    }
                )
    return out