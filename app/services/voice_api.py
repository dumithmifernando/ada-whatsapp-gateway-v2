import json
import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.entities import Project, VoiceJob
from app.models.schemas import MediaRequest, VoiceSendRequest, VoiceSynthesizeRequest, VoiceTranscribeRequest
from app.services.ada_client import ada_client
from app.providers.ada import AdaProvider
from app.providers.factory import get_provider
from app.services.media_service import download_audio, host_audio
from app.services.metering import enforce_reseller_quota, record_usage
from app.services.voice_client import get_voice_provider


async def _transcribe(project: Project, request: VoiceTranscribeRequest, db: AsyncSession) -> dict:
    audio, mime = await download_audio(request.media_url)
    transcript = await get_voice_provider().transcribe(audio, request.media_mime or mime, settings.voice_language_codes)
    seconds = max(1, len(audio) // 16000)
    await record_usage(db, project, channel_type="voice", units=seconds, unit_type="voice_second")
    await record_usage(db, project, channel_type="voice", units=seconds, unit_type="stt_second")
    return {
        "text": transcript.text,
        "language": transcript.language,
        "media_url": request.media_url,
        "media_mime": request.media_mime or mime,
    }


async def _run_job(job_id: int, project_id: int, request: VoiceTranscribeRequest) -> None:
    async with SessionLocal() as db:
        job = await db.get(VoiceJob, job_id)
        project = await db.get(Project, project_id)
        if not job or not project:
            return
        try:
            result = await _transcribe(project, request, db)
            job.status = "completed"
            job.result_json = json.dumps(result)
        except Exception as error:
            job.status = "failed"
            job.result_json = json.dumps({"error": type(error).__name__})
        await db.commit()
        if job.callback_url:
            try:
                async with httpx.AsyncClient(timeout=settings.voice_timeout_seconds) as client:
                    await client.post(job.callback_url, json={"job_id": job.id, "status": job.status, "result": json.loads(job.result_json)})
            except httpx.RequestError:
                pass


async def transcribe(project: Project, request: VoiceTranscribeRequest, db: AsyncSession, background_tasks) -> dict:
    audio, _ = await download_audio(request.media_url)
    if len(audio) <= settings.voice_long_audio_bytes:
        return await _transcribe(project, request, db)
    job = VoiceJob(project_id=project.id, operation="transcribe", status="pending", callback_url=request.callback_url)
    db.add(job)
    await db.commit()
    await db.refresh(job)
    background_tasks.add_task(_run_job, job.id, project.id, request)
    return {"job_id": job.id, "status": "pending"}


async def synthesize(project: Project, request: VoiceSynthesizeRequest, db: AsyncSession) -> dict:
    result = await get_voice_provider().synthesize(request.text, request.language, request.voice)
    hosted = host_audio(result.content, result.content_type, result.extension)
    await record_usage(db, project, channel_type="voice", units=len(request.text), unit_type="tts_char")
    return {"media_url": hosted.url, "media_mime": result.content_type, "expires_at": hosted.expires_at}


async def send(project: Project, request: VoiceSendRequest, db: AsyncSession) -> dict:
    await enforce_reseller_quota(db, project)
    result = await synthesize(project, VoiceSynthesizeRequest(text=request.text, language=request.language, voice=request.voice), db)
    sender = request.from_number
    if not sender:
        from app.services.project_registry import resolve_sender_for_project
        sender = await resolve_sender_for_project(db, project)
    from app.services.project_registry import get_number
    number = await get_number(db, sender)
    if number is None:
        raise HTTPException(status_code=404, detail="WhatsApp number not found")
    provider = get_provider(number)
    if isinstance(provider, AdaProvider):
        provider.client = ada_client
    ada_result, payload = await provider.send_message(
        number,
        {"operation": "media", "request": MediaRequest(
            to_number=request.to_number, from_number=sender, media_type="audio",
            media_url=result["media_url"], channel=request.channel,
        )},
    )
    return ada_result


async def get_job(db: AsyncSession, project: Project, job_id: int) -> dict:
    job = (await db.execute(select(VoiceJob).where(VoiceJob.id == job_id, VoiceJob.project_id == project.id))).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Voice job not found")
    return {"job_id": job.id, "status": job.status, "result": json.loads(job.result_json or "{}")}
