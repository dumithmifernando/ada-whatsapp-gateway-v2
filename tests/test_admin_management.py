from unittest.mock import AsyncMock

import httpx
import pytest

from app.services import registry_service


ADMIN_HEADERS = {"X-Admin-Key": "replace-admin-key"}


@pytest.mark.asyncio
async def test_registry_lists_and_updates_bindings_numbers_and_projects(api_client, single_project):
    bindings = await api_client.get("/api/admin/bindings", headers=ADMIN_HEADERS)
    assert bindings.status_code == 200
    assert bindings.json()[0]["project_code"] == "billing-test"

    binding_id = bindings.json()[0]["id"]
    updated_binding = await api_client.patch(
        f"/api/admin/bindings/{binding_id}",
        headers=ADMIN_HEADERS,
        json={"menu_label": "Invoices", "route_keywords": ["invoice"], "enabled": False},
    )
    assert updated_binding.status_code == 200
    assert updated_binding.json()["enabled"] is False

    updated_number = await api_client.patch(
        "/api/admin/numbers/94710000001",
        headers=ADMIN_HEADERS,
        json={"display_name": "Updated Test Number", "enabled": False},
    )
    assert updated_number.status_code == 200
    assert updated_number.json()["enabled"] is False

    updated_project = await api_client.patch(
        "/api/admin/projects/billing-test",
        headers=ADMIN_HEADERS,
        json={"name": "Updated Billing App", "enabled": False},
    )
    assert updated_project.status_code == 200
    assert updated_project.json()["enabled"] is False


@pytest.mark.asyncio
async def test_project_archive_restore_and_url_validation(api_client, single_project):
    validation = await api_client.post(
        "/api/admin/projects/billing-test/validate-url",
        headers=ADMIN_HEADERS,
    )
    assert validation.status_code == 200
    assert validation.json()["valid"] is True

    invalid = await api_client.post(
        "/api/admin/projects",
        headers=ADMIN_HEADERS,
        json={"code": "bad-url", "name": "Bad URL", "base_url": "not-a-url"},
    )
    assert invalid.status_code == 422

    archived = await api_client.post(
        "/api/admin/projects/billing-test/archive",
        headers=ADMIN_HEADERS,
    )
    assert archived.status_code == 200
    assert archived.json()["enabled"] is False
    assert archived.json()["archived_at"] is not None

    restored = await api_client.post(
        "/api/admin/projects/billing-test/restore",
        headers=ADMIN_HEADERS,
    )
    assert restored.status_code == 200
    assert restored.json()["enabled"] is True
    assert restored.json()["archived_at"] is None


@pytest.mark.asyncio
async def test_project_health_reports_downstream_response(
    api_client, single_project, monkeypatch
):
    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc_value, traceback):
            return False

        async def get(self, url):
            return httpx.Response(200, text="healthy")

    monkeypatch.setattr(registry_service.httpx, "AsyncClient", lambda timeout: FakeClient())
    response = await api_client.get(
        "/api/admin/projects/billing-test/health",
        headers=ADMIN_HEADERS,
    )

    assert response.status_code == 200
    assert response.json()["healthy"] is True
    assert response.json()["reachable"] is True
    assert response.json()["status_code"] == 200