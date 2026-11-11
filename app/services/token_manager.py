import asyncio
import time
import httpx
import logging
from app.core.config import settings


class ADATokenManager:
    def __init__(self):
        self._token: str | None = None
        self._expires_at: float = 0
        self._lock = asyncio.Lock()

    async def get_token(self, force_refresh: bool = False) -> str:
        if not force_refresh and self._token and time.time() < self._expires_at:
            return self._token

        async with self._lock:
            if not force_refresh and self._token and time.time() < self._expires_at:
                return self._token

            async with httpx.AsyncClient(timeout=30) as client:
                r = await client.post(
                    settings.ada_login_url or f"{settings.ada_base_url}/user/login",
                    json={"email": settings.ada_email, "password": settings.ada_password},
                )
                r.raise_for_status()
                body = r.json()

            if not getattr(self, "_response_shape_logged", False):
                logging.getLogger(__name__).info("ADA login response keys: %s", self._shape(body))
                self._response_shape_logged = True
            token = self._extract_token(body)
            self._token = token
            self._expires_at = time.time() + settings.ada_token_ttl_seconds
            return token

    @staticmethod
    def _extract_token(body: dict) -> str:
        candidates = [
            body.get("token"),
            body.get("accessToken"),
            body.get("access_token"),
            (body.get("data") or {}).get("token") if isinstance(body.get("data"), dict) else None,
            (body.get("data") or {}).get("accessToken") if isinstance(body.get("data"), dict) else None,
            (body.get("data") or {}).get("access_token") if isinstance(body.get("data"), dict) else None,
        ]
        for value in candidates:
            if value:
                return value
        raise RuntimeError("ADA login succeeded but token could not be found in response")

    @staticmethod
    def _shape(value):
        if isinstance(value, dict):
            return {key: ("<redacted>" if "token" in key.lower() or "password" in key.lower() else ADATokenManager._shape(item))
                    for key, item in value.items()}
        if isinstance(value, list):
            return [ADATokenManager._shape(item) for item in value[:3]]
        return type(value).__name__


token_manager = ADATokenManager()
