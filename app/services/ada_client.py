import httpx
from fastapi import HTTPException
from app.core.config import settings
from app.services.token_manager import token_manager


class ADAClient:
    async def _headers(self):
        return {"Authorization": f"Bearer {await token_manager.get_token()}", "Content-Type": "application/json"}

    async def _request(self, method: str, url: str, *, json=None, params=None):
        headers = await self._headers()
        async with httpx.AsyncClient(timeout=45) as client:
            response = await client.request(method, url, json=json, params=params, headers=headers)
            body = self._safe_json(response)
            invalid_token = response.status_code in (401, 403) or (
                isinstance(body, dict) and body.get("errorCode") == 10002
            )
            if invalid_token:
                headers["Authorization"] = f"Bearer {await token_manager.get_token(force_refresh=True)}"
                response = await client.request(method, url, json=json, params=params, headers=headers)
                body = self._safe_json(response)
        if response.status_code >= 400:
            code = body.get("errorCode") if isinstance(body, dict) else None
            known = {
                10002: (502, "ADA_INVALID_ACCESS_TOKEN"),
                10202: (400, "ADA_MISSING_PARAMETER"),
                10702: (400, "ADA_SENDER_ACCOUNT_NOT_FOUND"),
                11201: (400, "ADA_TEMPLATE_NOT_FOUND_OR_NOT_APPROVED"),
                11202: (409, "ADA_TEMPLATE_ALREADY_EXISTS"),
                99999: (502, "ADA_GENERAL_ERROR"),
            }
            status, error = known.get(code, (502, "ADA_REQUEST_FAILED"))
            raise HTTPException(status_code=status, detail={
                "error": error, "errorCode": code,
                "message": body.get("message") if isinstance(body, dict) else body,
            })
        return body

    @staticmethod
    def _safe_json(response):
        try:
            return response.json()
        except Exception:
            return {"raw": response.text}

    @staticmethod
    def _validate_common(from_number, to_number):
        if not from_number or not to_number:
            raise HTTPException(status_code=400, detail="from and to are required")

    @staticmethod
    def _validate_list(items):
        if len(items) > 10 or any(len(item if isinstance(item, str) else item.get("title", "")) > 24 for item in items):
            raise HTTPException(status_code=400, detail="listData is limited to 10 items of 24 characters")

    @staticmethod
    def _validate_buttons(buttons):
        if len(buttons) > 3 or any(len(item) > 20 for item in buttons):
            raise HTTPException(status_code=400, detail="buttons are limited to 3 items of 20 characters")

    def _message_url(self):
        return settings.ada_message_url or f"{settings.ada_base_url}/message"

    async def download_media(self, media_url: str) -> tuple[bytes, str]:
        token = await token_manager.get_token()
        async with httpx.AsyncClient(timeout=settings.voice_timeout_seconds) as client:
            response = await client.get(media_url, headers={"Authorization": f"Bearer {token}"})
            if response.status_code in {401, 403}:
                response = await client.get(media_url)
        response.raise_for_status()
        return response.content, response.headers.get("content-type", "application/octet-stream").split(";", 1)[0].lower()

    async def send_template(self, from_number, req):
        self._validate_common(from_number, req.to_number)
        payload = {"platform": "WA", "from": from_number, "to": req.to_number, "type": "template",
                   "templateName": req.template_name, "templateLang": req.template_lang,
                   "templateData": req.template_data}
        for key in ("header_type", "header", "template_button"):
            value = getattr(req, key, None)
            if value:
                payload[{"header_type": "headerType", "template_button": "templateButton"}.get(key, key)] = value
        return await self._request("POST", self._message_url(), json=payload), payload

    async def send_text(self, from_number, req):
        self._validate_common(from_number, req.to_number)
        payload = {"platform": "WA", "from": from_number, "to": req.to_number, "type": "text", "text": req.text}
        if req.channel:
            payload["channel"] = req.channel
        return await self._request("POST", self._message_url(), json=payload), payload

    async def send_list(self, from_number, to_number, text, list_title, list_data, channel="FLOW"):
        self._validate_common(from_number, to_number)
        self._validate_list(list_data)
        payload = {"platform": "WA", "from": from_number, "to": to_number, "type": "list", "text": text,
                   "listTitle": list_title, "listData": list_data, "channel": channel}
        return await self._request("POST", self._message_url(), json=payload), payload

    async def send_button(self, from_number, req):
        self._validate_common(from_number, req.to_number)
        self._validate_buttons(req.buttons)
        payload = {"platform": "WA", "from": from_number, "to": req.to_number, "type": "button",
                   "text": req.text, "buttons": req.buttons, "channel": req.channel}
        if req.header_type:
            payload["headerType"] = req.header_type
        if req.header:
            payload["header"] = req.header
        if req.footer:
            payload["footer"] = req.footer
        return await self._request("POST", self._message_url(), json=payload), payload

    async def send_media(self, from_number, req):
        self._validate_common(from_number, req.to_number)
        payload = {"platform": "WA", "from": from_number, "to": req.to_number, "type": "media",
                   "mediaType": req.media_type, "mediaUrl": req.media_url}
        if req.text:
            payload["text"] = req.text
        if req.channel:
            payload["channel"] = req.channel
        return await self._request("POST", self._message_url(), json=payload), payload

    async def send_multiple(self, from_number, req):
        self._validate_common(from_number, req.to_number)
        payload = {"platform": "WA", "from": from_number, "to": req.to_number, "type": "msgList",
                   "messages": [m.model_dump(exclude_none=True) for m in req.messages]}
        return await self._request("POST", self._message_url(), json=payload), payload

    async def get_status(self, msg_id: str):
        return await self._request("GET", settings.ada_status_url or f"{settings.ada_base_url}/message/status",
                                   params={"msgId": msg_id})

    async def get_waba_ids(self):
        return await self._request("POST", settings.ada_waba_id_url or f"{settings.ada_base_url}/template/wabaid", json={})

    async def upload_media(self, filename: str, content: bytes, content_type: str | None = None):
        headers = {"Authorization": f"Bearer {await token_manager.get_token()}"}
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                f"{settings.ada_base_url}/message/upload-media",
                headers=headers,
                files={"file": (filename, content, content_type or "application/octet-stream")},
            )
        body = self._safe_json(response)
        if response.status_code >= 400:
            raise HTTPException(502, detail={"error": "ADA_MEDIA_UPLOAD_FAILED", "ada_response": body})
        return body

    async def create_template(self, payload: dict):
        return await self._request("POST", f"{settings.ada_base_url}/template", json=payload)

    async def list_templates(self, page_no: int = 1):
        return await self._request("GET", f"{settings.ada_base_url}/template", params={"pageNo": page_no})

    async def delete_template(self, template_id: str):
        return await self._request("DELETE", f"{settings.ada_base_url}/template", params={"id": template_id})


ada_client = ADAClient()
