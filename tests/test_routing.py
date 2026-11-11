import pytest
from sqlalchemy import select

from app.models.entities import MessageLog, Project, ProjectNumberBinding, WhatsAppNumber
from app.services import router_service
from app.services.session_manager import get_active_session


@pytest.mark.asyncio
async def test_dedicated_number_message_is_forwarded_without_session(
    db_session, single_project, monkeypatch
):
    forwarded = {}

    async def fake_forward(db, project, payload):
        forwarded["project"] = project
        forwarded["payload"] = payload
        return {"routed": True, "project_code": project.code}

    monkeypatch.setattr(router_service, "forward_to_project", fake_forward)
    payload = {
        "eventType": "Message",
        "accountNo": "94710000001",
        "fromNo": "94771234567",
        "type": "text",
        "text": "hello",
        "data": {"id": "message-1"},
    }

    result = await router_service.route_incoming(db_session, payload)

    assert result == {"routed": True, "project_code": "billing-test"}
    assert forwarded["project"] is single_project
    assert "menu_sent" not in result
    session = await get_active_session(db_session, "94710000001", "94771234567")
    assert session is None


@pytest.mark.asyncio
async def test_shared_number_unknown_message_sends_menu(
    db_session, single_project, ada_mock
):
    second_project = type(single_project)(
        code="faults-test",
        name="Faults Test App",
        base_url="http://faults.test",
        api_key="faults-secret",
        enabled=True,
    )
    number = (
        await db_session.execute(
            select(WhatsAppNumber).where(WhatsAppNumber.business_number == "94710000001")
        )
    ).scalar_one()
    binding = ProjectNumberBinding(
        project=second_project,
        whatsapp_number=number,
        menu_label="Faults",
        menu_description="Report a fault",
        route_keywords_json='["fault"]',
        menu_order=2,
        enabled=True,
    )
    db_session.add(binding)
    await db_session.commit()

    result = await router_service.route_incoming(
        db_session,
        {
            "eventType": "Message",
            "accountNo": "94710000001",
            "fromNo": "94771234567",
            "type": "text",
            "text": "unknown request",
        },
    )

    assert result["routed"] is False
    assert result["menu_sent"] is True
    ada_mock.send_list.assert_awaited_once()
    assert len(ada_mock.send_list.await_args.args[4]) == 2
    log = (await db_session.execute(select(MessageLog))).scalar_one()
    assert log.direction == "outbound"
    assert log.message_type == "list"
    assert log.ada_message_id == "menu-message-id"
    assert log.project_code is None


async def _add_second_binding(db_session, single_project):
    number = (
        await db_session.execute(
            select(WhatsAppNumber).where(WhatsAppNumber.business_number == "94710000001")
        )
    ).scalar_one()
    second_project = Project(
        code="faults-test",
        name="Faults Test App",
        base_url="http://faults.test",
        enabled=True,
    )
    db_session.add(
        ProjectNumberBinding(
            project=second_project,
            whatsapp_number=number,
            menu_label="Faults",
            route_keywords_json='["fault"]',
            menu_order=2,
            enabled=True,
        )
    )
    await db_session.commit()


@pytest.mark.asyncio
async def test_shared_routing_matches_phrases_and_interactive_replies(
    db_session, single_project, monkeypatch
):
    await _add_second_binding(db_session, single_project)
    forwarded = []

    async def fake_forward(db, project, payload):
        forwarded.append(project.code)
        return {"routed": True, "project_code": project.code}

    monkeypatch.setattr(router_service, "forward_to_project", fake_forward)
    phrase_result = await router_service.route_incoming(
        db_session,
        {"accountNo": "94710000001", "fromNo": "94771234567", "text": "Please report a fault!"},
    )
    assert phrase_result["project_code"] == "faults-test"

    await router_service.end_session(db_session, "94710000001", "94771234567")
    interactive_result = await router_service.route_incoming(
        db_session,
        {
            "accountNo": "94710000001",
            "fromNo": "94771234567",
            "data": {
                "id": "ada-incoming-id",
                "list_reply": {"title": "Billing"},
            },
        },
    )
    assert interactive_result["project_code"] == "billing-test"
    assert forwarded == ["faults-test", "billing-test"]


@pytest.mark.asyncio
async def test_ambiguous_routing_falls_back_to_menu(db_session, single_project, ada_mock):
    await _add_second_binding(db_session, single_project)
    second = (await db_session.execute(
        select(ProjectNumberBinding).where(ProjectNumberBinding.menu_label == "Faults")
    )).scalar_one()
    second.route_keywords_json = '["help"]'
    single_binding = (await db_session.execute(
        select(ProjectNumberBinding).where(ProjectNumberBinding.menu_label == "Billing")
    )).scalar_one()
    single_binding.route_keywords_json = '["help"]'
    await db_session.commit()

    result = await router_service.route_incoming(
        db_session,
        {"accountNo": "94710000001", "fromNo": "94771234567", "text": "help me"},
    )

    assert result["menu_sent"] is True
    ada_mock.send_list.assert_awaited_once()