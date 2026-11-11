import pytest

from app.core.config import settings


@pytest.mark.asyncio
async def test_liveness_readiness_and_metrics(api_client):
    live = await api_client.get("/health/live")
    ready = await api_client.get("/health/ready")
    metrics = await api_client.get("/metrics")

    assert live.status_code == 200
    assert live.json()["status"] == "ok"
    assert ready.status_code in {200, 503}
    assert metrics.status_code == 200
    assert "ada_gateway_http_requests_total" in metrics.text


@pytest.mark.asyncio
async def test_rate_limit_is_configurable_and_health_is_exempt(api_client):
    original_limit = settings.rate_limit_requests
    original_window = settings.rate_limit_window_seconds
    settings.rate_limit_requests = 1
    settings.rate_limit_window_seconds = 60
    try:
        first = await api_client.get("/openapi.json")
        second = await api_client.get("/openapi.json")
        health = await api_client.get("/health/live")
    finally:
        settings.rate_limit_requests = original_limit
        settings.rate_limit_window_seconds = original_window

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.headers["Retry-After"] == "60"
    assert health.status_code == 200