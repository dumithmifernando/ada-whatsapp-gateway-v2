import json
import logging
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware

from app.core.metrics import HTTP_ERRORS, HTTP_LATENCY, HTTP_REQUESTS


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in ("request_id", "method", "path", "status_code", "duration_ms"):
            value = getattr(record, key, None)
            if value is not None:
                data[key] = value
        return json.dumps(data, ensure_ascii=True)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)


class ObservabilityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        started = time.perf_counter()
        logger = logging.getLogger("ada.gateway.http")
        try:
            response = await call_next(request)
        except Exception:
            HTTP_ERRORS.labels(request.method, request.url.path).inc()
            raise

        duration = time.perf_counter() - started
        duration_ms = round(duration * 1000, 3)
        HTTP_REQUESTS.labels(request.method, request.url.path, str(response.status_code)).inc()
        HTTP_LATENCY.labels(request.method, request.url.path).observe(duration)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "http_request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self._requests: dict[str, list[float]] = {}

    async def dispatch(self, request, call_next):
        from app.core.config import settings
        from app.db.session import SessionLocal
        from app.models.entities import Project, Reseller
        from sqlalchemy import select

        limit = settings.rate_limit_requests
        category = "default"
        if request.url.path.startswith("/v1/internal/"):
            category = "internal"
            limit = settings.internal_rate_limit_requests
        elif request.url.path.startswith("/v1/reseller/"):
            category = "reseller"
            limit = settings.reseller_rate_limit_standard
            project_code = request.headers.get("X-Project-Code")
            if project_code:
                async with SessionLocal() as db:
                    project = (await db.execute(
                        select(Project).where(Project.code == project_code)
                    )).scalar_one_or_none()
                    if project and project.api_key_reseller_id:
                        reseller = (await db.execute(
                            select(Reseller).where(Reseller.id == project.api_key_reseller_id)
                        )).scalar_one_or_none()
                        plan = (reseller.plan if reseller else "standard").lower()
                        limit = (
                            settings.reseller_rate_limit_premium
                            if plan == "premium"
                            else settings.reseller_rate_limit_standard
                        )
        if limit <= 0 or request.url.path in {"/health", "/health/live", "/health/ready", "/metrics"}:
            return await call_next(request)

        now = time.monotonic()
        window = max(settings.rate_limit_window_seconds, 1)
        key = f"{category}:{request.headers.get('X-Project-Code') or (request.client.host if request.client else 'unknown')}"
        recent = [timestamp for timestamp in self._requests.get(key, []) if now - timestamp < window]
        if len(recent) >= limit:
            from fastapi.responses import JSONResponse

            self._requests[key] = recent
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded"},
                headers={"Retry-After": str(window)},
            )

        recent.append(now)
        self._requests[key] = recent
        return await call_next(request)