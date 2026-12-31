from asyncio import to_thread
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from services.course_service.app.db.session import AsyncSessionLocal
from services.course_service.app.models.course import Scene, ScenePayload
from services.course_service.app.tracing.recorder import trace_recorder
from services.export_service.app.formats import html_document, zip_document
from services.export_service.app.jobs import QUEUE
from services.export_service.app.models import ExportJob
from services.export_service.app.ppt.document import lesson_deck
from services.export_service.app.ppt.teaching import render_course_ppt
from services.generation_service.app.localization import LANGUAGE_NAMES, localized_snapshot
from services.generation_service.app.narration import narrate_chapter
from services.harness_runtime.app.telemetry import operation
from services.knowledge_service.app.jobs.queue import get_redis_settings
from services.knowledge_service.app.services.storage import object_storage
from services.render_service.app.video import render_video

FORMATS = {
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "html": "text/html",
    "zip": "application/zip",
    "mp4": "video/mp4",
}


async def save_artifact(job_id, artifact, status, error=None):
    async with AsyncSessionLocal.begin() as db:
        saved = await db.get(ExportJob, job_id)
        saved.artifact, saved.status, saved.error = artifact, status, error


async def prepare_deck(job):
    document = deepcopy(job.document)
    locale = document.get("export_locale", "zh-CN")
    # Automatic exports already use the generation language. Manual exports can switch it.
    sources = document.pop("slide_sources", {})
    for slide in document["scenes"]:
        source = sources.get(slide["id"])
        if not source or source["content_locale"] == locale:
            continue
        scene = Scene(id=UUID(slide["id"]), version_id=job.version_id, scene_type="slide",
                      title=slide["title"], **source)
        payload = ScenePayload(scene_id=scene.id, payload_json=slide["payload"])
        slide.update(await localized_snapshot(scene, payload, locale, job.owner_id))

    mode = document["course_metadata"].get("ppt_mode", "course")
    concepts = {item["id"]: item for item in document["curriculum"]["concepts"]}
    for chapter in document["curriculum"]["chapters"]:
        missing = [
            scene for scene in document["scenes"]
            if scene["type"] == "slide" and scene["chapter_id"] == chapter["id"]
            and not (scene["payload"].get("narration") or "").strip()
        ]
        concept = concepts.get(chapter["id"], {})
        evidence = [
            item for item in document["evidence_manifest"]
            if item["evidence_id"] in concept.get("evidence_ids", ())
        ]
        for start in range(0, len(missing), 2):
            await narrate_chapter(
                missing[start:start + 2], chapter=chapter["title"],
                objective=concept.get("objective", ""), language=LANGUAGE_NAMES[locale],
                evidence=evidence, trace_id=job.trace_id, actor_id=job.owner_id, mode=mode,
            )
    return lesson_deck(document)


async def export_ppt(job, record):
    deck = await prepare_deck(job)
    pptx, html = await to_thread(render_course_ppt, deck)
    files = {}
    for extension, data in (("pptx", pptx), ("html", html)):
        name = f"course-{deck.skill}.{extension}"
        key = f"exports/{job.id}/{name}"
        media_type = FORMATS[extension]
        await object_storage.put_bytes(key=key, data=data, content_type=media_type)
        files[extension] = {"key": key, "bytes": len(data), "content_type": media_type, "filename": name}
    variant = {**files["pptx"], "html": files["html"]}
    artifact = {**files["pptx"], "variants": {deck.skill: variant}}
    await save_artifact(job.id, artifact, "success")
    record.update(bytes=len(pptx) + len(html), slides=len(deck.pages), template=deck.skill, renderer="python-pptx")
    await trace_recorder.success(trace_id=job.trace_id, output_json=artifact)


async def export_course(ctx, item_id: str):
    async with AsyncSessionLocal.begin() as db:
        job = await db.get(ExportJob, UUID(item_id), with_for_update=True)
        if job.status in {"success", "partial"}:
            return
        job.status = "processing"
    key = f"exports/{job.id}/course.{job.format}"
    media_type = FORMATS[job.format]
    try:
        async with operation(job.trace_id, "render", f"export.{job.format}", {
            "course_version_id": str(job.version_id), "format": job.format,
        }, job.owner_id) as record:
            if job.format == "pptx":
                await export_ppt(job, record)
                return
            if job.format == "mp4":
                with TemporaryDirectory(prefix="eduagent-video-") as directory:
                    output = Path(directory) / "course.mp4"
                    await render_video(job.document, output)
                    data = await to_thread(output.read_bytes)
            elif job.format == "zip":
                data = await to_thread(zip_document, job.document)
            else:
                data = html_document(job.document).encode()
            await object_storage.put_bytes(key=key, data=data, content_type=media_type)
            record.update(bytes=len(data), format=job.format)
        artifact = {"key": key, "bytes": len(data), "content_type": media_type}
        await save_artifact(job.id, artifact, "success")
        await trace_recorder.success(trace_id=job.trace_id, output_json=artifact)
    except Exception as exc:
        async with AsyncSessionLocal.begin() as db:
            saved = await db.get(ExportJob, job.id)
            saved.status, saved.error = "failed", str(exc)
        await trace_recorder.failure(trace_id=job.trace_id, error=exc)
        raise


class WorkerSettings:
    functions = (export_course,)
    redis_settings = get_redis_settings()
    queue_name = QUEUE
    max_jobs = 1
    max_tries = 2
    job_timeout = 480
