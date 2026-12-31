import asyncio
from uuid import UUID, uuid4

from arq import create_pool
from arq.jobs import Job
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select, text

from services.agent_service.app.teaching import TeacherStyle
from services.course_service.app.api.routes.content import current_user_id
from services.course_service.app.db.session import AsyncSessionLocal
from services.course_service.app.models.course import Chapter, Course, Scene, ScenePayload
from services.course_service.app.services.workflow_stream import event_stream, sse
from services.generation_service.app.graph import OutlineRequest
from .models import LearningJob
from .self_study import Level, palette, recommend_level
from services.knowledge_service.app.api.routes.materials import upload_material
from services.knowledge_service.app.jobs.queue import get_redis_settings

router = APIRouter(prefix="/learning-courses")
QUEUE = "edu:chapters"


def queue_key(job):
    return f"chapter:{job.id}:{job.epoch}:{job.done}:{bool(job.outline)}"


async def abort_generation(key):
    pool = await create_pool(get_redis_settings())
    try:
        await Job(key, pool, _queue_name=QUEUE).abort(timeout=5)
    finally:
        await pool.aclose()


async def enqueue(job, redis):
    key = queue_key(job)
    await redis.enqueue_job("produce", str(job.id), job.epoch, job.done, bool(job.outline),
                            _queue_name=QUEUE, _job_id=key, _expires=86400)


async def dispatch(job):
    pool = await create_pool(get_redis_settings())
    try:
        await enqueue(job, pool)
    finally:
        await pool.aclose()


@router.post("/level")
async def suggested_level(payload: dict[str,str], student_id: UUID = Depends(current_user_id)):
    from services.learner_service.app.memory import recall
    items = await recall(student_id, payload["topic"][:500], top_k=8)
    return {"level": recommend_level(items)}


@router.post("/generate", status_code=202)
async def student_course(
    template: UploadFile | None = File(None),
    student_id: UUID = Depends(current_user_id), topic: str = Form(default="", max_length=500),
    level: Level = Form("beginner"), interactive: bool = Form(True),
    material: list[UploadFile] = File(default=[]), teacher_style: TeacherStyle = Form(default="guided"),
):
    topic = topic.strip()
    if not topic and not material:
        raise HTTPException(422, "Enter a topic or choose a course file")
    print(f"[learn.entry] level={level} teacher={teacher_style} materials={len(material)}", flush=True)
    if any(file.size > 10 * 1024 * 1024 for file in material):
        raise HTTPException(413, "The course file must be 10 MB or smaller")
    theme, layouts = None, []
    if template:
        from .ppt_import import read_pptx, template_layout
        from .ppt_theme import extract_theme
        from fastapi.concurrency import run_in_threadpool
        data = await template.read()
        try:
            theme = extract_theme(data)
            layouts = template_layout(await run_in_threadpool(read_pptx,data))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    title = topic or "、".join(item.filename for item in material)
    course_id = uuid4()
    async with AsyncSessionLocal() as db:
        db.add(Course(id=course_id, owner_id=student_id, title=title[:200]))
        await db.flush()
        locale = await db.scalar(text("SELECT settings->>'language' FROM learner_preferences WHERE actor=:actor"),
                                 {"actor": student_id}) or "zh-CN"
        material_ids = []
        for file in material:
            source = await upload_material(course_id, file, student_id, None, db)
            material_ids.append(source.id)
        request = OutlineRequest(topic=title[:500], audience=level, use_materials=bool(material_ids),
                                 material_ids=material_ids or None, locale=locale, design=palette(title),
                                 depth="standard", ppt_theme=theme, ppt_layouts=layouts)
        job = LearningJob(id=uuid4(), course_id=course_id, owner_id=student_id, status="queued",
                          spec={"request": request.model_dump(mode="json"), "teacher_style": teacher_style,
                                "level": level, "interactive": interactive})
        db.add(job)
        await db.commit()
    await dispatch(job)
    return job.public()


async def snapshot(owner):
    async with AsyncSessionLocal() as db:
        jobs = await db.scalars(select(LearningJob).where(LearningJob.owner_id == owner)
                                .order_by(LearningJob.created_at.desc()))
        return [job.public() for job in jobs]


@router.get("/tasks")
async def tasks(owner: UUID = Depends(current_user_id)):
    return await snapshot(owner)


@router.get("/progress")
async def progress(owner: UUID = Depends(current_user_id)):
    async def changes():
        previous = None
        while True:
            items = await snapshot(owner)
            if previous != items:
                yield sse("jobs", items)
                previous = items
            else:
                yield ": waiting\n\n"
            if not any(j["status"] in ("queued", "outline", "draft", "indexing") for j in items):
                break
            await asyncio.sleep(3)
    return event_stream(changes())


@router.post("/tasks/{task_id}/{action}")
async def control(task_id: UUID, action: str, background: BackgroundTasks,
                  owner: UUID = Depends(current_user_id)):
    async with AsyncSessionLocal.begin() as db:
        job = await db.get(LearningJob, task_id, with_for_update=True)
        if not job or job.owner_id != owner:
            raise HTTPException(404, "Course task not found")
        if action == "cancel" and job.status in ("queued", "indexing", "outline", "draft"):
            background.add_task(abort_generation, queue_key(job))
            job.status = "cancelled"
        elif action == "resume" and job.status in ("cancelled", "failed"):
            job.status = "queued"
        else:
            raise HTTPException(409, "Task state has changed")
        job.epoch += 1
        job.error = None
    if job.status == "queued":
        await dispatch(job)
    return job.public()


async def insert_chapters(db, document, version_id, content_locale, offset=0):
    db.add_all([
        Chapter(id=chapter.id, version_id=version_id, title=chapter.title, order_no=chapter.order_no + offset)
        for chapter in document.curriculum.chapters
    ])
    await db.flush()
    db.add_all([
        Scene(id=scene.id, version_id=version_id, chapter_id=scene.chapter_id,
              title=scene.title, order_no=scene.order_no, scene_type=scene.type, revision=1,
              content_locale=content_locale)
        for scene in document.scenes
    ])
    await db.flush()
    db.add_all([
        ScenePayload(scene_id=scene.id, payload_json=scene.payload.model_dump(mode="json"))
        for scene in document.scenes
    ])
