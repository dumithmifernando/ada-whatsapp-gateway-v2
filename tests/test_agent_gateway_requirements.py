from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models.entities import Project, ProjectNumberBinding, WhatsAppNumber
from app.services import router_service
from app.services.project_registry import resolve_sender_for_project


@pytest.mark.asyncio
async def test_dedicated_numbers_route_only_to_their_projects(
    db_session, single_project, monkeypatch
):
    second_project = Project(
        code="support-test",
        name="Support Test App",
        base_url="http://support.test",
        gateway_secret="support-gateway-secret",
        enabled=True,
    )
    second_number = WhatsAppNumber(
        business_number="94710000002",
        display_name="Support Number",
        enabled=True,
    )
    db_session.add(
        ProjectNumberBinding(
            project=second_project,
            whatsapp_number=second_number,
            menu_label="Support",
            enabled=True,
        )
    )
    await db_session.commit()

    forwarded = []

    async def fake_forward(db, project, payload):
        forwarded.append((project.code, payload["accountNo"]))
        return {"routed": True, "project_code": project.code}

    monkeypatch.setattr(router_service, "forward_to_project", fake_forward)

    await router_service.route_incoming(
        db_session,
        {"accountNo": "94710000001", "fromNo": "94771234567", "data": {"id": "a"}},
    )
    await router_service.route_incoming(
        db_session,
        {"accountNo": "94710000002", "fromNo": "94771234567", "data": {"id": "b"}},
    )

    assert forwarded == [
        ("billing-test", "94710000001"),
        ("support-test", "94710000002"),
    ]


@pytest.mark.asyncio
async def test_unknown_disabled_and_archived_projects_are_not_forwarded(
    db_session, single_project, monkeypatch
):
    forwarded = []

    async def fake_forward(db, project, payload):
        forwarded.append(project.code)
        return {"routed": True}

    monkeypatch.setattr(router_service, "forward_to_project", fake_forward)

    unknown = await router_service.route_incoming(
        db_session,
        {"accountNo": "94710000009", "fromNo": "94771234567"},
    )
    assert unknown["routed"] is False

    single_project.enabled = False
    await db_session.commit()
    disabled = await router_service.route_incoming(
        db_session,
        {"accountNo": "94710000001", "fromNo": "94771234567"},
    )
    assert disabled["routed"] is False

    single_project.enabled = True
    single_project.archived_at = datetime.now(timezone.utc)
    await db_session.commit()
    archived = await router_service.route_incoming(
        db_session,
        {"accountNo": "94710000001", "fromNo": "94771234567"},
    )
    assert archived["routed"] is False
    assert forwarded == []


@pytest.mark.asyncio
async def test_project_cannot_send_from_another_project_number(
    db_session, single_project
):
    with pytest.raises(HTTPException) as error:
        await resolve_sender_for_project(
            db_session,
            single_project,
            "94710000002",
        )

    assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_onboard_company_creates_project_secret_key_and_binding(
    api_client, db_session
):
    response = await api_client.post(
        "/api/admin/onboard",
        headers={"X-Admin-Key": "replace-admin-key"},
        json={
            "code": "new-company",
            "name": "New Company",
            "agent_url": "https://agent.example.com",
            "business_number": "94710000003",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["api_key"]
    assert body["gateway_secret"]
    project = (
        await db_session.execute(select(Project).where(Project.code == "new-company"))
    ).scalar_one()
    binding = (
        await db_session.execute(
            select(ProjectNumberBinding).where(
                ProjectNumberBinding.project_id == project.id
            )
        )
    ).scalar_one()
    assert binding.whatsapp_number_id
