"""One queue turn per chapter. Only committed chapters are visible to learners."""
import asyncio
import logging
from os import getenv
from uuid import UUID

import httpx
from arq import Retry, cron
from eduagent_course_dsl import CourseDocument
from sqlalchemy import select
from services.generation_service.app.models import LearningJob
from services.harness_runtime.app.providers import transient
from services.learner_service.app.models import LearningEvent

from services.agent_service.app.models import ClassroomSession
from services.course_service.app.db.session import AsyncSessionLocal
from services.course_service.app.models.course import Course, CourseVersion
from services.course_service.app.tracing.recorder import trace_recorder
from services.generation_service.app.graph import course_generation_graph, narrate
from services.generation_service.app.tasks import QUEUE, enqueue, insert_chapters
from services.knowledge_service.app.jobs.queue import get_redis_settings
from services.knowledge_service.app.models.knowledge import Material
from services.knowledge_service.app.services.material_processor import material_processor
from services.learner_service.app.memory import recall, consolidate

log = logging.getLogger(__name__)
ACTIVE = ("queued", "draft", "indexing", "outline")


async def reconcile(ctx):
    async with AsyncSessionLocal() as db:
        rows = await db.scalars(select(LearningJob).where(LearningJob.status.in_(ACTIVE)))
        for row in rows:
            await enqueue(row, ctx["redis"])


async def append(db, job, document):
    first = not job.done
    if first:
        version = CourseVersion(id=job.id, course_id=job.course_id, version_no=1, state="published",
                                generation_metadata={"personal": True, "agent_roster": document.agent_roster, "ppt_theme":job.spec["request"].get("ppt_theme")})
        db.add(version)
        await db.flush()
        course = await db.get(Course, job.course_id)
        course.current_version_id = job.id
        course.title, course.description = job.outline["title"], job.outline["description"]
    else:
        version = await db.get(CourseVersion, job.id)
    meta = version.generation_metadata
    sources = {e["evidence_id"]: e for e in meta.get("evidence_manifest", []) + document.evidence_manifest}
    version.generation_metadata = {**meta, "concepts": meta.get("concepts", []) + document.curriculum.concepts,
                                   "evidence_manifest": list(sources.values())}
    await insert_chapters(db, document, job.id, job.spec["request"]["locale"], job.done)
    job.spec = {k: v for k, v in job.spec.items() if k != "validated_chapter"}
    job.done += 1
    job.status = "completed" if job.done == len(job.outline["chapters"]) else "queued"
    if first:
        session = ClassroomSession(course_version_id=job.id, student_id=job.owner_id,
                                   teacher_style=job.spec["teacher_style"])
        db.add(session)
        await db.flush()
        return f"/internal/warm/{session.id}/{document.scenes[0].id}"
    return None


def chapter_mode(recent, memories):
    if recent:
        if recent[0].score < .8:
            return "bridge"
        if recent[0].detail.get("phase") in ("transfer","retest"):
            return "extend"
    if any(m["mistakes"] for m in memories):
        return "bridge"
    if any((m.get("mastery") or 0)>=.75 and m["attempts"]>=2 for m in memories):
        return "extend"
    return "standard"


def current_step(job, epoch, done, drafted):
    return (job is not None and job.status in ACTIVE
            and (job.epoch, job.done, bool(job.outline)) == (epoch, done, drafted))


async def generate_step(state, job, epoch, done):
    """Save validated scenes before the slower narration call. Never publish a partial chapter."""
    if state["phase"] == "outline":
        return await course_generation_graph.ainvoke(state)
    saved = job.spec.get("validated_chapter")
    if saved and saved["index"] == done:
        document = saved["document"]
        state.update(document=document, attempt=saved["attempt"], evidence=document["evidence_manifest"])
        await trace_recorder.event(trace_id=state["trace_id"], seq=1, node="resume",
                                   event_type="generation.resume", payload_json={"chapter": done + 1})
        return {**await narrate(state), "errors": []}
    result = {}
    async for updates in course_generation_graph.astream(state, stream_mode="updates"):
        for node, changes in updates.items():
            result.update(changes)
            if node == "validate" and not changes["errors"]:
                async with AsyncSessionLocal.begin() as db:
                    current = await db.get(LearningJob, job.id, with_for_update=True)
                    if not current_step(current, epoch, done, True):
                        return None
                    current.spec = {**current.spec, "validated_chapter": {
                        "index": done, "attempt": result["attempt"], "document": changes["document"],
                        "mode": state["chapter_mode"],
                    }}
    return result


async def produce(ctx, key, epoch, done, drafted):
    task = UUID(key)
    async with AsyncSessionLocal.begin() as db:
        job = await db.get(LearningJob, task, with_for_update=True)
        if not current_step(job, epoch, done, drafted):
            return
        request = job.spec["request"]
        phase = "draft" if drafted else "outline"
        material_ids = request["material_ids"]
        index = []
        if material_ids and not drafted:
            index = list(await db.scalars(select(Material.id).where(
                Material.id.in_([UUID(v) for v in material_ids]), Material.status != "ready")))
        job.error = None
        job.status = "indexing" if index else phase
    trace = await trace_recorder.start(
        trace_type="generation", source_service="generation-service", operation=f"generation.student.{phase}",
        actor_type="student", actor_id=job.owner_id, course_id=job.course_id,
        input_json={"task": key, "chapter": done + 1, "topic": request["topic"]})
    warm = None
    try:
        if index:
            for material_id in index:
                await material_processor.process(material_id=material_id, owner_id=job.owner_id)
            async with AsyncSessionLocal.begin() as db:
                current = await db.get(LearningJob, task, with_for_update=True)
                if not current_step(current, epoch, done, drafted):
                    await trace_recorder.success(trace_id=trace, output_json={"cancelled": True})
                    return
                current.status = phase
        state = {
            "phase": phase, "request": request, "owner_id": job.owner_id, "trace_id": trace,
            "metadata": {"course_id": str(job.course_id), "version_id": key, "version_no": 1,
                         "state": "published", "title": job.public()["title"][:180]},
            "personal": True, "teacher_style": job.spec["teacher_style"], "chapter_offset": done,
        }
        if "level" in job.spec:
            state["request"] = {**request, "level": job.spec["level"], "interactive": job.spec["interactive"]}
        topic = request["topic"]
        if drafted:
            topic += " " + job.outline["chapters"][done]["objective"]
        saved = job.spec.get("validated_chapter")
        if drafted and saved and saved["index"] == done:
            state["chapter_mode"] = saved["mode"]
        else:
            state["learner_memory"] = await recall(job.owner_id, topic)
            if drafted:
                recent = []
                if done:
                    async with AsyncSessionLocal() as db:
                        recent = list(await db.scalars(select(LearningEvent).where(
                            LearningEvent.student_id == job.owner_id, LearningEvent.course_id == job.course_id,
                            LearningEvent.detail["origin"].as_string().is_distinct_from("scripted")
                        ).order_by(LearningEvent.created_at.desc()).limit(1)))
                state["chapter_mode"] = chapter_mode(recent, state["learner_memory"])
                state.update(outline={"chapters": [job.outline["chapters"][done]]}, full_outline=job.outline)
        result = await generate_step(state, job, epoch, done)
        if result is None:
            await trace_recorder.success(trace_id=trace, output_json={"discarded": True})
            return
        if result["errors"]:
            raise ValueError(result["errors"][0]["msg"])
        async with AsyncSessionLocal.begin() as db:
            job = await db.get(LearningJob, task, with_for_update=True)
            if not current_step(job, epoch, done, drafted):
                await trace_recorder.success(trace_id=trace, output_json={"discarded": True})
                return
            if drafted:
                warm = await append(db, job, CourseDocument.model_validate(result["document"]))
            else:
                job.outline = result["outline"]
                job.status = "queued"
    except asyncio.CancelledError:
        await trace_recorder.failure(trace_id=trace, error=InterruptedError("Chapter interrupted"))
        raise
    except Exception as exc:
        # ARQ defers once without occupying the single chapter worker.
        retry = (isinstance(exc, TimeoutError) or transient(exc)) and ctx.get("job_try", 1) == 1
        async with AsyncSessionLocal.begin() as db:
            job = await db.get(LearningJob, task, with_for_update=True)
            current = current_step(job, epoch, done, drafted)
            if current:
                job.status = "queued" if retry else "failed"
                job.error = None if retry else f"{phase} · {type(exc).__name__}"
        await trace_recorder.failure(trace_id=trace, error=exc)
        if not current:
            return
        if retry:
            raise Retry(defer=10) from exc
        raise
    await trace_recorder.success(trace_id=trace, output_json={"done": job.done, "status": job.status,
                                    "mode": state.get("chapter_mode"), "attempt": ctx.get("job_try", 1)})
    if job.status == "queued":
        await enqueue(job, ctx["redis"])
    if warm:
        await warm_audio(warm,request["locale"],job.owner_id)


async def warm_audio(warm,locale,owner):
    async with httpx.AsyncClient(timeout=100) as client:
        try:
            response = await client.post(getenv("AGENT_SERVICE_URL", "http://127.0.0.1:8004") + warm,
                                         params={"locale":locale},
                                         headers={"X-User-Id":str(owner)})
            response.raise_for_status()
        except httpx.HTTPError:
            log.exception("First slide audio unavailable for %s", warm)


class WorkerSettings:
    redis_settings = get_redis_settings()
    queue_name = QUEUE
    functions = (produce,)
    cron_jobs = (cron(consolidate, second={5,25,45}),cron(reconcile, minute=set(range(0, 60, 2)), run_at_startup=True),)
    max_jobs = 1
    allow_abort_jobs = True
    keep_result = 0
    job_timeout = 900
