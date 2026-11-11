from contextlib import asynccontextmanager
import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from app.core.config import settings
from app.db.init_db import init_db
from app.db.session import engine
from app.core.observability import ObservabilityMiddleware, RateLimitMiddleware, configure_logging
from app.api import (
    admin_ada, admin_logs, admin_projects, internal_text, internal_voice,
    media, messages, reseller_text, reseller_voice, sessions, usage, webhook,
    webhook_sprout,
)
from app.providers.exceptions import NotSupportedByProvider
from app.providers.exceptions import SproutError
from app.providers.sprout import set_shared_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    if settings.app_env.lower() not in {"test", "testing"}:
        settings.validate_ada_credentials()
    await init_db()
    client = httpx.AsyncClient()
    set_shared_client(client)
    try:
        yield
    finally:
        await client.aclose()
        set_shared_client(None)


app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    description="ADA WhatsApp Gateway with DB-backed Project Registry and shared-number Session Manager.",
    openapi_tags=[
        {"name": "Internal-Text", "description": "Internal tenant text messaging APIs."},
        {"name": "Internal-Voice", "description": "Internal tenant WhatsApp voice-note APIs."},
        {"name": "Reseller-Text", "description": "Reseller-isolated text messaging APIs."},
        {"name": "Reseller-Voice", "description": "Reseller-isolated WhatsApp voice-note APIs."},
        {"name": "Admin", "description": "Administrative and cross-tenant operations."},
    ],
    lifespan=lifespan,
)


@app.exception_handler(NotSupportedByProvider)
async def not_supported_by_provider_handler(request: Request, error: NotSupportedByProvider):
    return JSONResponse(
        status_code=400,
        content={"detail": {"error": "NOT_SUPPORTED_BY_PROVIDER", "message": str(error)}},
    )


@app.exception_handler(SproutError)
async def sprout_error_handler(request: Request, error: SproutError):
    return JSONResponse(
        status_code=error.http_status,
        content={
            "code": error.code,
            "message": error.message,
            "provider": "sprout",
            "retryable": error.retryable,
        },
    )
app.add_middleware(ObservabilityMiddleware)
app.add_middleware(RateLimitMiddleware)

app.include_router(messages.router)
app.include_router(internal_text.router)
app.include_router(reseller_text.router)
app.include_router(internal_voice.router)
app.include_router(reseller_voice.router)
app.include_router(usage.router)
app.include_router(webhook.router)
app.include_router(webhook_sprout.router)
app.include_router(media.router)
app.include_router(admin_projects.router)
app.include_router(sessions.router)
app.include_router(admin_ada.router)
app.include_router(admin_logs.router)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": "2.0.0",
        "env": settings.app_env,
    }


@app.get("/health/live", include_in_schema=False)
async def live_health():
    return {"status": "ok", "service": settings.app_name}


@app.get("/health/ready", include_in_schema=False)
async def ready_health():
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception as error:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "database": "unavailable", "error": type(error).__name__},
        )
    return {"status": "ready", "database": "ok"}


@app.get("/metrics", include_in_schema=False)
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
