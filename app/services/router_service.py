import logging
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.core.config import settings
from app.models.entities import Project
from app.services.project_registry import (
    binding_match_score,
    enabled_bindings_for_number,
    normalize_routing_text,
)
from app.services.session_manager import (
    get_active_session,
    activate_session,
    end_session,
    refresh_session,
)
from app.services.project_forwarder import forward_to_project
from app.services.ada_client import ada_client
from app.services.project_registry import get_number
from app.providers.ada import AdaProvider
from app.providers.factory import get_provider
from app.services.message_logger import log_message
from app.services.agent_client import forward_to_slt_corp

logger = logging.getLogger(__name__)


async def _forward_project(db: AsyncSession, project: Project, payload: dict):
    return await _forward_project_with_mode(db, project, payload, None)


async def _forward_project_with_mode(
    db: AsyncSession,
    project: Project,
    payload: dict,
    reply_mode: str | None,
):
    if project.code == "slt-corp":
        return await forward_to_slt_corp(db, project, payload, reply_mode=reply_mode)
    return await forward_to_project(db, project, payload)


def _mask_phone(value: str) -> str:
    if len(value) <= 4:
        return "***"
    return f"{value[:2]}***{value[-2:]}"


def _customer_number(payload: dict) -> str:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    return str(payload.get("fromNo") or data.get("custNo") or "")


def _text(payload: dict) -> str:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    for container in (payload, data):
        for key in ("text", "title", "reply", "selectedRowTitle", "selectedRowId"):
            value = container.get(key)
            if value:
                return str(value).strip()

    containers = []
    for key in ("interactive", "list_reply", "button_reply", "listReply", "buttonReply"):
        value = data.get(key)
        if isinstance(value, dict):
            containers.append(value)
    for container in containers:
        for key in ("text", "title", "reply", "selectedRowTitle", "selectedRowId", "id"):
            value = container.get(key)
            if value:
                return str(value).strip()
    return ""


async def _project_by_code(db: AsyncSession, code: str) -> Project | None:
    q = await db.execute(
        select(Project).where(
            Project.code == code,
            Project.enabled.is_(True),
            Project.archived_at.is_(None),
        )
    )
    return q.scalar_one_or_none()


async def _send_shared_number_menu(db: AsyncSession, business_number: str, customer_number: str, bindings):
    # ADA non-template list messages are used because this is sent directly after
    # an inbound customer message, i.e. inside an active WhatsApp service session.
    list_data = []
    for b in bindings[:10]:
        item = {"title": b.menu_label[:24]}
        if b.menu_description:
            item["description"] = b.menu_description
        list_data.append(item)

    number = await get_number(db, business_number)
    if number is None:
        return {"error": "number_not_found"}, {}
    provider = get_provider(number)
    if isinstance(provider, AdaProvider):
        provider.client = ada_client
    try:
        result, payload = await provider.send_message(
            number,
            {"operation": "list", "request": SimpleNamespace(
                to_number=customer_number,
                text="Please choose a service:",
                list_title="Main Menu",
                items=list_data,
                channel="FLOW",
            )},
        )
    except Exception:
        logger.exception(
            "Shared menu list send failed for business=%s customer=%s",
            _mask_phone(business_number),
            _mask_phone(customer_number),
        )
        try:
            result, payload = await provider.send_message(
                number,
                {"operation": "text", "request": SimpleNamespace(
                    to_number=customer_number,
                    text="Please choose a service:\n"
                    + "\n".join(f"{index}. {binding.menu_label[:24]}" for index, binding in enumerate(bindings[:10], 1)),
                    channel="FLOW",
                )},
            )
        except Exception:
            logger.exception(
                "Shared menu text fallback failed for business=%s customer=%s",
                _mask_phone(business_number),
                _mask_phone(customer_number),
            )
            return {"error": "menu_send_failed"}, {}
    response_data = result.get("data") if isinstance(result, dict) else None
    if isinstance(response_data, list) and response_data:
        ada_message_id = str(response_data[0])
    elif isinstance(response_data, dict) and response_data.get("id"):
        ada_message_id = str(response_data["id"])
    else:
        ada_message_id = None
    await log_message(
        db,
        direction="outbound",
        payload=payload,
        business_number=business_number,
        customer_number=customer_number,
        message_type="list",
        ada_message_id=ada_message_id,
        status="accepted",
    )
    return result, payload


async def route_incoming(
    db: AsyncSession,
    payload: dict,
    *,
    defer_agent_forward: bool = False,
    reply_mode: str | None = None,
):
    business_number = str(payload.get("accountNo") or "")
    customer_number = _customer_number(payload)
    incoming_text = _text(payload)
    normalized_text = normalize_routing_text(incoming_text)

    bindings = await enabled_bindings_for_number(db, business_number)
    if not bindings:
        return {"routed": False, "reason": "No enabled project is bound to this WhatsApp number"}

    # A dedicated number routes directly without shared-number session state.
    if len(bindings) == 1:
        project = bindings[0].project
        return await _forward_project_with_mode(db, project, payload, reply_mode)

    # Shared number: global menu command closes current session and returns menu.
    if normalized_text in {normalize_routing_text(command) for command in settings.menu_commands}:
        await end_session(db, business_number, customer_number)
        result, _ = await _send_shared_number_menu(db, business_number, customer_number, bindings)
        return {"routed": False, "menu_sent": True, "ada_response": result}

    # Shared number: existing session wins.
    session = await get_active_session(db, business_number, customer_number)
    if session:
        project = await _project_by_code(db, session.active_project_code)
        if project:
            result = await _forward_project_with_mode(db, project, payload, reply_mode)
            await refresh_session(db, session)
            return result

    # Shared number: no session. Try menu labels, project codes and routing keywords.
    matches = []
    if normalized_text.isdigit():
        position = int(normalized_text)
        if 1 <= position <= len(bindings):
            matches.append((10000, bindings[position - 1]))
    matches.extend(
        (binding_match_score(binding, incoming_text), binding) for binding in bindings
    )
    matches = [(score, binding) for score, binding in matches if score > 0]
    if matches:
        best_score = max(score for score, _ in matches)
        best_bindings = [binding for score, binding in matches if score == best_score]
        if len(best_bindings) == 1:
            binding = best_bindings[0]
            await activate_session(
                db,
                business_number,
                customer_number,
                binding.project.code,
                context={"routing_mode": "shared_number_selection", "selected_by": incoming_text},
            )
            return await _forward_project_with_mode(db, binding.project, payload, reply_mode)

    # Nothing matched; gateway owns service selection and presents the menu.
    result, _ = await _send_shared_number_menu(db, business_number, customer_number, bindings)
    return {
        "routed": False,
        "menu_sent": True,
        "reason": "No active session; service selection required",
        "ada_response": result,
    }
