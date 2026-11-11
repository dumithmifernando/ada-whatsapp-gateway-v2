from types import SimpleNamespace
from typing import Any

from app.providers.exceptions import NotSupportedByProvider
from app.services.ada_client import ADAClient, ada_client


class AdaProvider:
    def __init__(self, client: ADAClient | Any = ada_client):
        self.client = client

    async def send_message(self, number: Any, payload: dict) -> tuple[dict, dict]:
        operation = payload.get("operation")
        request = payload.get("request")
        if operation == "text":
            return await self.client.send_text(number.business_number, request)
        if operation == "template":
            return await self.client.send_template(number.business_number, request)
        if operation == "list":
            return await self.client.send_list(
                number.business_number,
                request.to_number,
                request.text,
                request.list_title,
                request.items,
                request.channel,
            )
        if operation == "button":
            return await self.client.send_button(number.business_number, request)
        if operation == "media":
            return await self.client.send_media(number.business_number, request)
        if operation == "multiple":
            return await self.client.send_multiple(number.business_number, request)
        if operation == "raw":
            raise NotSupportedByProvider("ADA does not support provider voice permission requests")
        raise ValueError(f"Unknown ADA message operation: {operation}")

    async def list_templates(self, number: Any, **query: Any) -> dict:
        return await self.client.list_templates(**query)

    async def create_template(self, number: Any, body: dict) -> dict:
        return await self.client.create_template(body)

    async def edit_template(self, number: Any, template_id: str, body: dict) -> dict:
        raise NotSupportedByProvider("ADA does not support editing templates through the gateway")

    async def delete_template(self, number: Any, template_id: str, name: str | None = None) -> dict:
        return await self.client.delete_template(template_id)

    async def call_action(self, number: Any, body: dict) -> dict:
        raise NotSupportedByProvider("ADA does not support provider voice call actions")

    async def get_call_settings(self, number: Any) -> dict:
        raise NotSupportedByProvider("ADA does not support provider voice call settings")

    async def set_call_settings(self, number: Any, body: dict) -> dict:
        raise NotSupportedByProvider("ADA does not support provider voice call settings")

    async def get_call_permission(self, number: Any, user_wa_id: str) -> dict:
        raise NotSupportedByProvider("ADA does not support provider call permissions")

    async def upload_media(self, filename: str, content: bytes, content_type: str | None = None):
        return await self.client.upload_media(filename, content, content_type)

    async def get_status(self, message_id: str):
        return await self.client.get_status(message_id)

    async def get_waba_ids(self):
        return await self.client.get_waba_ids()
