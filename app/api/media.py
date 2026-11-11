from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app.services.media_service import get_hosted_audio


router = APIRouter(tags=["media"])


@router.get("/media/tts/{token}.{extension}", include_in_schema=False)
async def hosted_tts(token: str, extension: str):
    audio = get_hosted_audio(token)
    if not audio:
        raise HTTPException(status_code=404, detail="Audio expired or not found")
    content, content_type = audio
    return Response(content=content, media_type=content_type, headers={"Cache-Control": "no-store"})
