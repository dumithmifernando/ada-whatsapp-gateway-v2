from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.encryption import decrypt
from app.models.entities import Project, ProjectNumberBinding, Reseller, WhatsAppNumber
from app.services import provider_api


@pytest.mark.asyncio
async def test_internal_voice_provider_operations_return_not_supported_for_ada(
    api_client, single_project
):
    response = await api_client.get(
        "/v1/internal/voice/settings",
        headers={"X-Project-Code": "billing-test", "X-Project-Key": "billing-secret"},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["error"] == "NOT_SUPPORTED_BY_PROVIDER"


@pytest.mark.asyncio
async def test_internal_template_route_uses_provider(api_client, single_project, monkeypatch):
    provider = AsyncMock()
    provider.list_templates.return_value = {"data": [{"name": "welcome"}]}
    monkeypatch.setattr(
        provider_api,
        "project_number",
        AsyncMock(return_value=(object(), provider)),
    )
    response = await api_client.get(
        "/v1/internal/text/templates",
        headers={"X-Project-Code": "billing-test", "X-Project-Key": "billing-secret"},
    )
    assert response.status_code == 200
    assert response.json()["data"][0]["name"] == "welcome"
    provider.list_templates.assert_awaited_once()


@pytest.mark.asyncio
async def test_reseller_template_route_cannot_use_another_resellers_number(
    api_client, db_session
):
    first = Reseller(name="First", monthly_quota=100)
    second = Reseller(name="Second", monthly_quota=100)
    db_session.add_all([first, second])
    await db_session.flush()
    project = Project(
        code="reseller-project",
        name="Reseller Project",
        base_url="https://project.test",
        tenant_type="reseller",
        api_key_hash=__import__("app.core.key_hashing", fromlist=["hash_api_key"]).hash_api_key("secret"),
        api_key_scopes_json='["reseller:text"]',
        api_key_reseller_id=first.id,
    )
    number = WhatsAppNumber(
        business_number="94710000002",
        provider="ada",
        enabled=True,
    )
    db_session.add_all([project, number])
    await db_session.flush()
    own_binding = ProjectNumberBinding(
        project_id=project.id,
        whatsapp_number_id=number.id,
        menu_label="Service",
    )
    db_session.add(own_binding)
    await db_session.commit()

    response = await api_client.get(
        "/v1/reseller/text/templates?business_number=94710000001",
        headers={"X-Project-Code": "reseller-project", "X-Project-Key": "secret"},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_admin_sprout_secrets_are_encrypted_and_not_returned(
    api_client, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "field_encryption_key", "invalid")
    from cryptography.fernet import Fernet

    monkeypatch.setattr(settings, "field_encryption_key", Fernet.generate_key().decode())
    response = await api_client.post(
        "/api/admin/numbers",
        headers={"X-Admin-Key": settings.admin_api_key},
        json={
            "business_number": "94710000003",
            "provider": "sprout",
            "phone_number_id": "phone-1",
            "waba_id": "waba-1",
            "provider_key": "provider-secret",
            "webhook_secret": "webhook-secret",
        },
    )
    assert response.status_code == 200
    assert "provider_key" not in response.json()
    assert "webhook_secret" not in response.json()
    row = (
        await db_session.execute(
            select(WhatsAppNumber).where(WhatsAppNumber.business_number == "94710000003")
        )
    ).scalar_one()
    assert decrypt(row.provider_key_enc) == "provider-secret"
    assert decrypt(row.webhook_secret_enc) == "webhook-secret"
