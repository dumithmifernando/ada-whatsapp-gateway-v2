import asyncio
import logging
from typing import Any

import httpx

from app.core.encryption import decrypt
from app.providers.base import VoiceProvider, WhatsAppProvider
from app.providers.exceptions import NotSupportedByProvider, SproutError


logger = logging.getLogger(__name__)
_shared_client: httpx.AsyncClient | None = None


def set_shared_client(client: httpx.AsyncClient | None) -> None:
    global _shared_client
    _shared_client = client


class SproutProvider(WhatsAppProvider, VoiceProvider):
    def __init__(self, base_url: str, client: httpx.AsyncClient):
        self.base_url = base_url.rstrip("/")
        self.client = client

    @staticmethod
    def _token(number: Any) -> str:
        if not number.provider_key_enc:
            raise SproutError(401, "MISSING_PROVIDER_KEY", "Sprout provider key is not configured", {})
        return decrypt(number.provider_key_enc)

    def _headers(self, number: Any) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token(number)}",
            "Content-Type": "application/json",
        }

    async def _req(
        self,
        method: str,
        path: str,
        number: Any,
        *,
        json: dict | None = None,
        params: dict | None = None,
    ) -> dict:
        url = f"{self.base_url}/{path.lstrip('/')}"
        retry_transport = method.upper() == "GET"
        retry_response = method.upper() == "GET" or path.endswith("/settings")
        attempts = 2 if retry_transport else 1
        for attempt in range(attempts):
            try:
                response = await self.client.request(
                    method,
                    url,
                    headers=self._headers(number),
                    json=json,
                    params=params,
                    timeout=10.0,
                )
            except httpx.TransportError:
                if attempt + 1 < attempts:
                    await asyncio.sleep(0.1)
                    continue
                raise

            body = self._body(response)
            if response.status_code >= 400 or self._is_error(body):
                error = self._error(response, body)
                if retry_response and error.retryable and attempt == 0:
                    await asyncio.sleep(0.1)
                    continue
                logger.warning(
                    "sprout_request_failed method=%s path=%s status=%s code=%s",
                    method,
                    path,
                    response.status_code,
                    error.code,
                )
                raise error
            return body
        raise RuntimeError("Sprout request failed without a response")

    @staticmethod
    def _body(response: httpx.Response) -> dict:
        try:
            body = response.json()
        except ValueError:
            body = {"raw": response.text}
        return body if isinstance(body, dict) else {"data": body}

    @staticmethod
    def _is_error(body: dict) -> bool:
        return isinstance(body.get("error"), (str, dict))

    @staticmethod
    def _error(response: httpx.Response, body: dict) -> SproutError:
        error = body.get("error")
        if isinstance(error, str):
            code = body.get("code") or "SPROUT_REQUEST_FAILED"
            message = error
        elif isinstance(error, dict):
            code = error.get("code") or body.get("code") or "SPROUT_REQUEST_FAILED"
            message = error.get("message") or str(error)
        else:
            code = body.get("code") or "SPROUT_REQUEST_FAILED"
            message = body.get("message") or response.reason_phrase
        return SproutError(response.status_code, code, message, body)

    @staticmethod
    def _recipient(value: str) -> str:
        return value[1:] if value.startswith("+") else value

    def _message_body(self, payload: dict) -> dict:
        request = payload.get("request", payload.get("body", {}))
        operation = payload.get("operation")
        if operation == "text":
            return {
                "to": self._recipient(request.to_number),
                "type": "text",
                "text": {"body": request.text},
            }
        if operation == "template":
            return {
                "to": self._recipient(request.to_number),
                "type": "template",
                "template": {
                    "name": request.template_name,
                    "language": {"code": request.template_lang},
                    "data": request.template_data,
                },
            }
        if operation in {"list", "button"}:
            return {
                "to": self._recipient(request.to_number),
                "type": "interactive",
                "interactive": request.model_dump(exclude_none=True),
            }
        if operation == "media":
            raise NotSupportedByProvider("Sprout does not support media messages through this gateway")
        if operation == "multiple":
            return {
                "to": self._recipient(request.to_number),
                "type": "interactive",
                "interactive": request.model_dump(exclude_none=True),
            }
        body = dict(request)
        if "to" in body:
            body["to"] = self._recipient(str(body["to"]))
        return body

    async def send_message(self, number: Any, payload: dict) -> tuple[dict, dict]:
        body = self._message_body(payload)
        result = await self._req(
            "POST",
            f"{number.phone_number_id}/messages",
            number,
            json=body,
        )
        return result, body

    async def list_templates(self, number: Any, **query: Any) -> dict:
        return await self._req("GET", f"{number.waba_id}/message_templates", number, params=query or None)

    async def create_template(self, number: Any, body: dict) -> dict:
        return await self._req("POST", f"{number.waba_id}/message_templates", number, json=body)

    async def edit_template(self, number: Any, template_id: str, body: dict) -> dict:
        return await self._req("POST", template_id, number, json=body)

    async def delete_template(self, number: Any, template_id: str, name: str | None = None) -> dict:
        return await self._req(
            "DELETE",
            f"{number.waba_id}/message_templates",
            number,
            params={"hsm_id": template_id, "name": name} if name is not None else {"hsm_id": template_id},
        )

    async def call_action(self, number: Any, body: dict) -> dict:
        return await self._req("POST", f"{number.phone_number_id}/calls", number, json=body)

    async def get_call_settings(self, number: Any) -> dict:
        return await self._req("GET", f"{number.phone_number_id}/settings", number)

    async def set_call_settings(self, number: Any, body: dict) -> dict:
        return await self._req("POST", f"{number.phone_number_id}/settings", number, json=body)

    async def get_call_permission(self, number: Any, user_wa_id: str) -> dict:
        return await self._req(
            "GET",
            f"{number.phone_number_id}/call_permissions",
            number,
            params={"user_wa_id": user_wa_id},
        )
