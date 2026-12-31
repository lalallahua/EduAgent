import asyncio
import json
import re
import wave
from base64 import b64decode, b64encode
from io import BytesIO
from uuid import UUID
from weakref import WeakValueDictionary

import httpx
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    UploadFile,
)
from fastapi.responses import Response
from minio.error import S3Error
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from services.agent_service.app.models import ClassroomEvent, ClassroomSession
from services.agent_service.app.teaching import CLASSROOM_VOICES, TEACHER_VOICES, LectureEdition
from services.course_service.app.api.routes.content import current_user_id
from services.course_service.app.db.session import AsyncSessionLocal, get_db
from services.course_service.app.models.course import Chapter, Scene
from services.course_service.app.services.scene_revision import ContentLocale
from services.course_service.app.tracing.recorder import trace_recorder
from services.harness_runtime.app.providers import QuotaExceeded, enforce_quota, providers, settings
from services.harness_runtime.app.telemetry import operation
from services.knowledge_service.app.services.storage import object_storage
from services.media_service.app.lectures import slide_lecture

app = FastAPI(title="EduAgent Media Service")
router = APIRouter()

# All classrooms on this process share the provider's synthesis slots.
lecture_slots = asyncio.Semaphore(2)
lecture_locks = WeakValueDictionary[str, asyncio.Lock]()
MISSING_AUDIO = {"NoSuchKey", "NoSuchObject", "NoSuchBucket"}


@app.get("/health")
async def health():
    return {"status": "ok", "service": "media-service"}


async def session_for(db, session_id, actor):
    session = await db.get(ClassroomSession, session_id)
    if session is None or session.student_id != actor:
        raise HTTPException(404, "Classroom not found")
    return session


def pcm_wav(audio, rate):
    stream = BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(audio)
    return stream.getvalue()


async def wav_audio(data):
    process = await asyncio.create_subprocess_exec(
        settings.ffmpeg_executable, "-loglevel", "error", "-i", "pipe:0", "-t", "45", "-ac", "1",
        "-ar", "16000", "-f", "s16le", "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    audio, _ = await process.communicate(data)
    if not audio or process.returncode:
        raise HTTPException(422, "Unable to decode this recording")
    return pcm_wav(audio, 16000)


def provider_connection(timeout):
    item = providers()[0]
    return item, httpx.AsyncClient(
        base_url=item.base_url.rstrip("/") + "/", timeout=timeout,
        headers={"Authorization": "Bearer " + item.api_key.get_secret_value()},
    )


async def synthesize_text(message: str, trace_id: UUID, actor: UUID, details: dict, *, voice: str) -> bytes:
    try:
        await enforce_quota(actor)
    except QuotaExceeded as error:
        raise HTTPException(429,"Daily model request quota reached") from error
    body = {
        "model": settings.media_tts_model, "stream": True, "enable_thinking": False,
        "modalities": ["text", "audio"], "audio": {"voice": voice, "format": "wav"},
        "messages": [
            {"role": "system", "content": "Read the provided text aloud exactly once, in its original language. Speak mathematical notation naturally. Stop immediately at the end, including when the text ends with a question. Do not answer or repeat it."},
            {"role": "user", "content": message},
        ],
    }
    item, client = provider_connection(65)
    async with operation(trace_id, "provider", "media.tts", {
        "provider": item.name, "model": body["model"], "voice": voice, **details,
    }, actor) as record:
        chunks = []
        async with client, client.stream("POST", "chat/completions", json=body) as result:
            result.raise_for_status()
            async for line in result.aiter_lines():
                if not line.startswith("data: {"):
                    continue
                choices = json.loads(line[6:]).get("choices") or []
                if choices:
                    if choices[0].get("finish_reason") == "length":
                        raise HTTPException(502, "Speech generation reached the output limit")
                    data = (choices[0]["delta"].get("audio") or {}).get("data")
                    if data:
                        chunks.append(data)
        if not chunks:
            raise HTTPException(502, "Speech provider returned no audio")
        audio = b64decode("".join(chunks))
        if not audio.startswith(b"RIFF"):
            audio = pcm_wav(audio, 24000)
        record["bytes"] = len(audio)
    return audio


@router.get("/classrooms/{session_id}/speech/{seq}")
async def synthesize(session_id: UUID, seq: int, actor: UUID = Depends(current_user_id),
                     db: AsyncSession = Depends(get_db)):
    await session_for(db, session_id, actor)
    event = await db.get(ClassroomEvent, (session_id, seq))
    board = event and event.type == "whiteboard.action" and event.payload.get("kind") == "write"
    if not event or (event.type != "agent.action" and not board):
        raise HTTPException(404, "Classroom message not found")
    await db.commit()
    if event.actor == "teacher":
        voice = TEACHER_VOICES[event.payload.get("teacher_style", "guided")]
    else:
        speaker = "ta" if event.actor == "ta" else event.payload.get("speaker_id") or "analysis"
        voice = CLASSROOM_VOICES.get(speaker, CLASSROOM_VOICES["analysis"])
    if board:
        key = f"boards/{session_id}/{event.trace_id}/{seq}/{settings.media_tts_model}/{voice}.wav"
        async with lecture_slots:
            try:
                audio = await object_storage.get_bytes(key=key)
            except S3Error as exc:
                if exc.code not in MISSING_AUDIO:
                    raise
                audio = await synthesize_text(event.payload["text"], event.trace_id, actor, {"board_seq": seq}, voice=voice)
                await object_storage.put_bytes(key=key, data=audio, content_type="audio/wav")
    else:
        audio = await synthesize_text(event.payload["message"], event.trace_id, actor, {"message_seq": seq}, voice=voice)
    return Response(audio, media_type="audio/wav")


@router.get("/classrooms/{session_id}/lectures/{scene_id}")
async def lecture_notes(
    session_id: UUID, scene_id: UUID, locale: ContentLocale,
    actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db),
):
    session = await session_for(db, session_id, actor)
    _, paragraphs, _ = await slide_lecture(db, session, scene_id, locale, actor)
    return {"paragraphs": paragraphs}


def lecture_prefix(scene, locale, edition, voice):
    return f"lectures/{scene.id}/{scene.revision}/{locale}/{edition}/{settings.media_tts_model}/{voice}"


def wav_seconds(header):
    with wave.open(BytesIO(header), "rb") as audio:
        return audio.getnframes() / audio.getframerate()


async def prepare_paragraph(key, text, paragraph, locale, scene, session, voice):
    async with lecture_slots:
        try:
            return wav_seconds(await object_storage.get_bytes(key=key, length=4096))
        except S3Error as error:
            if error.code not in MISSING_AUDIO:
                raise
        details = {"paragraph": paragraph, "locale": locale, "revision": scene.revision, "voice": voice}
        trace = await trace_recorder.start(
            trace_type="media", source_service="media-service", operation="slide.lecture_speech",
            actor_type="student", actor_id=session.student_id, scene_id=scene.id,
            course_version_id=session.course_version_id, input_json={"session_id": str(session.id), **details},
        )
        try:
            audio = await synthesize_text(text, trace, session.student_id, details, voice=voice)
            await object_storage.put_bytes(key=key, data=audio, content_type="audio/wav")
            await trace_recorder.success(trace_id=trace, output_json={"bytes": len(audio)})
            return wav_seconds(audio)
        except Exception as error:
            await trace_recorder.failure(trace_id=trace, error=error)
            if isinstance(error, HTTPException) and error.status_code==429:
                raise
            raise HTTPException(502, "Could not prepare lecture audio") from error


@router.post("/internal/warm/{session_id}/{scene_id}", status_code=202)
async def warm(session_id: UUID, scene_id: UUID, locale: ContentLocale, background: BackgroundTasks,
               actor: UUID = Depends(current_user_id)):
    async def run():
        async with AsyncSessionLocal() as db:
            await prepare_lecture(session_id, scene_id, locale, actor, db)
    background.add_task(run)
    return {"status": "accepted"}


@router.post("/classrooms/{session_id}/lectures/{scene_id}/prepare")
async def prepare_lecture(
    session_id: UUID, scene_id: UUID, locale: ContentLocale,
    actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db),
):
    session = await session_for(db, session_id, actor)
    scene, paragraphs, edition = await slide_lecture(db, session, scene_id, locale, actor)
    voice = TEACHER_VOICES[session.teacher_style]
    prefix = lecture_prefix(scene, locale, edition, voice)
    lock = lecture_locks.setdefault(prefix, asyncio.Lock())
    async with lock:
        results = await asyncio.gather(*(
            prepare_paragraph(f"{prefix}/{index}.wav", paragraph, index, locale, scene, session, voice)
            for index, paragraph in enumerate(paragraphs)
        ), return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result
    return {"paragraphs": paragraphs, "edition": edition, "durations": results}


def audio_byte_range(header: str, size: int) -> tuple[int, int]:
    match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", header)
    if match and any(match.groups()):
        first, last = match.groups()
        if first:
            start, end = int(first), min(int(last), size - 1) if last else size - 1
        else:
            start, end = max(0, size - int(last)), size - 1
        if start <= end:
            return start, end
    raise HTTPException(416, "Audio range is outside this recording", headers={"Content-Range": f"bytes */{size}"})


@router.get("/classrooms/{session_id}/lectures/{scene_id}/audio/{paragraph}")
async def lecture_audio(
    session_id: UUID, scene_id: UUID, paragraph: int, locale: ContentLocale,
    edition: LectureEdition = "narration",
    range_header: str | None = Header(default=None, alias="Range"),
    actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db),
):
    session = await session_for(db, session_id, actor)
    scene = await db.scalar(select(Scene).join(Chapter, Chapter.id == Scene.chapter_id).where(
        Scene.version_id == session.course_version_id,
    ).order_by(Chapter.order_no, Scene.order_no).offset(session.scene_index).limit(1))
    if session.status != "active" or scene is None or scene.id != scene_id or scene.scene_type != "slide":
        raise HTTPException(409, "Play lecture audio on the current slide")
    prefix = lecture_prefix(scene, locale, edition, TEACHER_VOICES[session.teacher_style])
    key = f"{prefix}/{paragraph}.wav"
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, no-store"}
    try:
        if range_header:
            size = (await object_storage.stat(key)).size
            start, end = audio_byte_range(range_header, size)
            audio = await object_storage.get_bytes(key=key, offset=start, length=end - start + 1)
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
            return Response(audio, status_code=206, media_type="audio/wav", headers=headers)
        audio = await object_storage.get_bytes(key=key)
    except S3Error as error:
        if error.code not in MISSING_AUDIO:
            raise
        raise HTTPException(404, "Lecture audio has not been prepared") from error
    return Response(audio, media_type="audio/wav", headers=headers)


@router.post("/classrooms/{session_id}/transcription")
async def transcribe(session_id: UUID, recording: UploadFile = File(...),
                     actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    session = await session_for(db, session_id, actor)
    data = await recording.read(8_000_001)
    if len(data) > 8_000_000:
        raise HTTPException(413, "Recording exceeds 8 MB")
    audio = await wav_audio(data)
    await enforce_quota(actor)
    parent = await db.scalar(select(ClassroomEvent.trace_id).where(
        ClassroomEvent.session_id == session_id,
    ).order_by(ClassroomEvent.seq.desc()).limit(1))
    if parent is None:
        parent = await trace_recorder.start(
            trace_type="media", source_service="media-service", operation="classroom.transcription",
            actor_id=actor, course_version_id=session.course_version_id,
            input_json={"session_id": str(session_id)},
        )
        own_trace = True
    else:
        own_trace = False
    item, client = provider_connection(65)
    try:
        async with operation(parent, "provider", "media.asr", {
            "provider": item.name, "model": settings.media_asr_model, "bytes": len(audio),
        }, actor) as record:
            body = {
                "model": settings.media_asr_model, "enable_thinking": False, "modalities": ["text"],
                "messages": [{
                    "role": "user", "content": [
                        {"type": "input_audio", "input_audio": {"data": "data:audio/wav;base64," + b64encode(audio).decode(), "format": "wav"}},
                        {"type": "text", "text": "Transcribe the speech verbatim in the original language. Output only the transcription."},
                    ],
                }],
            }
            async with client:
                response = await client.post("chat/completions", json=body)
                response.raise_for_status()
            text = response.json()["choices"][0]["message"]["content"].strip()
            record["characters"] = len(text)
        if own_trace:
            await trace_recorder.success(trace_id=parent, output_json={"characters": len(text)})
        return {"text": text, "trace_id": parent}
    except Exception as exc:
        if own_trace:
            await trace_recorder.failure(trace_id=parent, error=exc)
        raise


app.include_router(router)
