from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from services.agent_service.app.main import own_session, published_document, scene_translation
from services.learner_service.app.milestones import progress, RGB_STAGES, score_rgb
from services.course_service.app.api.routes.content import current_user_id
from services.course_service.app.db.session import get_db
from services.course_service.app.services.scene_revision import ContentLocale
from services.course_service.app.tracing.recorder import trace_recorder
from services.generation_service.app.localization import LANGUAGE_NAMES
from services.harness_runtime.app.providers import complete
from services.learner_service.app.learning import observe
from services.learner_service.app.models import ProjectSubmission

router = APIRouter()


class Submission(BaseModel):
    content: str = Field(min_length=1, max_length=12000)
    locale: ContentLocale | None = None


class Assessment(BaseModel):
    score: float = Field(ge=0, le=1)
    feedback: str = Field(min_length=1, max_length=3000)
    criteria: list[dict] = Field(default_factory=list)


def tasks(payload):
    return [
        {**value, "id": str(value.get("id", index + 1)), "title": value.get("title", f"Task {index + 1}")}
        for index, value in enumerate(payload["tasks"])
    ]


async def project(db, session_id, scene_id, actor, *, for_update=False):
    session = await own_session(db, session_id, actor, for_update=for_update)
    document = await published_document(db, session.course_version_id, actor)
    scene = next((item for item in document["scenes"] if item["id"] == str(scene_id) and item["type"] == "pbl"), None)
    if scene is None:
        raise HTTPException(404, "Project scene not found")
    return session, document, scene


@router.get("/classrooms/{session_id}/projects/{scene_id}")
async def get_project(session_id: UUID, scene_id: UUID, locale: ContentLocale | None = None,
                      actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    _, _, scene = await project(db, session_id, scene_id, actor)
    if locale:
        scene = await scene_translation(db, scene, locale, actor)
    rows = (await db.scalars(select(ProjectSubmission).where(
        ProjectSubmission.session_id == session_id, ProjectSubmission.scene_id == scene_id,
    ))).all()
    return {
        "tasks": tasks(scene["payload"]), "milestones": scene["payload"]["milestones"],
        "submissions": {row.task_id: {"revision": row.revision, "content": row.content, "assessment": row.assessment}
                        for row in rows},
    }


@router.post("/classrooms/{session_id}/projects/{scene_id}/tasks/{task_id}")
async def submit(session_id: UUID, scene_id: UUID, task_id: str, body: Submission,
                 actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    session, doc, scene = await project(db, session_id, scene_id, actor)
    if session.status != "active" or doc["scenes"][session.scene_index]["id"] != str(scene_id):
        raise HTTPException(409, "Open the project scene before submitting")
    if body.locale:
        scene = await scene_translation(db, scene, body.locale, actor)
    task = next((item for item in tasks(scene["payload"]) if item["id"] == task_id), None)
    if task is None:
        raise HTTPException(404, "Project task not found")
    course = UUID(doc["course_metadata"]["course_id"])
    await db.commit()
    trace_id = await trace_recorder.start(
        trace_type="classroom", source_service="learner-service", operation="project.assess",
        actor_id=actor, actor_type="student", course_id=course, scene_id=scene_id,
        course_version_id=session.course_version_id, input_json={"task_id": task_id, "content": body.content},
    )
    try:
        language = LANGUAGE_NAMES[body.locale] if body.locale else "the learner's language"
        prompt = (
            f"Evaluate the submitted work against the task and rubric. Write in {language}. "
            'Return JSON with score (0 to 1), feedback, and criteria (array of criterion results).'
        )
        assessment = Assessment.model_validate_json(await complete(prompt, {
            "goal": scene["payload"]["goal"], "task": task, "rubric": scene["payload"]["rubric"],
            "submission": body.content,
        }, structured=True, trace_id=trace_id, actor_id=actor)).model_dump()
        initial = insert(ProjectSubmission).values(
            session_id=session_id, scene_id=scene_id, task_id=task_id, revision=1,
            content=body.content, assessment=assessment, trace_id=trace_id,
        )
        saved = await db.scalar(initial.on_conflict_do_update(
            index_elements=["session_id", "scene_id", "task_id"],
            set_={"content": body.content, "assessment": assessment, "trace_id": trace_id,
                  "revision": ProjectSubmission.revision + 1},
        ).returning(ProjectSubmission.revision))
        chapter = next(item for item in doc["curriculum"]["chapters"] if item["id"] == scene["chapter_id"])
        delta = await observe(db, session=session, course=course, concept=chapter, scene=scene["id"],
                              trace=trace_id, kind="project", score=assessment["score"],
                              detail={"task_id": task_id, "phase": "practice", "misconception": assessment["feedback"][:300]})
        await db.commit()
        await trace_recorder.success(trace_id=trace_id, output_json={"assessment": assessment, "learning": delta})
        return {"revision": saved, "content": body.content, "assessment": assessment, "mastery": delta}
    except Exception as exc:
        await db.rollback()
        await trace_recorder.failure(trace_id=trace_id, error=exc)
        raise

class RgbChannels(BaseModel):
    red: int = Field(ge=0, le=255)
    green: int = Field(ge=0, le=255)
    blue: int = Field(ge=0, le=255)


class RgbRule(BaseModel):
    red: int = Field(ge=-255, le=255)
    green: int = Field(ge=-255, le=255)
    blue: int = Field(ge=-255, le=255)


class RgbDraft(BaseModel):
    channels: RgbChannels
    rationale: str = Field(default="", max_length=3000)
    rule: RgbRule | None = None


class RgbWork(RgbDraft):
    attempt: UUID


@router.get("/classrooms/{session_id}/projects/{scene_id}/rgb")
async def rgb_progress(session_id: UUID, scene_id: UUID, actor: UUID = Depends(current_user_id),
                       db: AsyncSession = Depends(get_db)):
    session, _, scene = await project(db, session_id, scene_id, actor)
    if (scene["payload"]["rubric"] or {}).get("runtime") != "eduagent-rgb":
        raise HTTPException(404, "Project scene not found")
    saved = session.state.get(str(scene_id), {}).get("rgb")
    if saved and "state" in saved:
        return saved
    return {**progress(RGB_STAGES), **(saved or {})}


@router.patch("/classrooms/{session_id}/projects/{scene_id}/rgb")
async def rgb_draft(session_id: UUID, scene_id: UUID, draft: RgbDraft, actor: UUID = Depends(current_user_id),
                    db: AsyncSession = Depends(get_db)):
    session, _, scene = await project(db, session_id, scene_id, actor, for_update=True)
    if (scene["payload"]["rubric"] or {}).get("runtime") != "eduagent-rgb":
        raise HTTPException(404, "Project scene not found")
    current = session.state.get(str(scene_id), {}).get("rgb") or {}
    value = {**current, "draft": draft.model_dump(mode="json")}
    key = str(scene_id)
    session.state = {**session.state, key: {**session.state.get(key, {}), "rgb": value}}
    await db.commit()
    return value


@router.post("/classrooms/{session_id}/projects/{scene_id}/rgb")
async def rgb_submit(session_id: UUID, scene_id: UUID, work: RgbWork, actor: UUID = Depends(current_user_id),
                     db: AsyncSession = Depends(get_db)):
    session, document, scene = await project(db, session_id, scene_id, actor, for_update=True)
    if (scene["payload"]["rubric"] or {}).get("runtime") != "eduagent-rgb":
        raise HTTPException(404, "Project scene not found")
    if session.status != "active" or document["scenes"][session.scene_index]["id"] != str(scene_id):
        raise HTTPException(409, "Open the project scene before submitting")
    saved = session.state.get(str(scene_id), {}).get("rgb") or {}
    if str(work.attempt) in saved.get("attempts", []):
        return saved
    project_data = score_rgb(work, saved.get("state"))
    report = project_data["report"]
    if not report:
        return saved
    reports = [*saved.get("reports", []), report]
    project_data.update(draft=work.model_dump(mode="json", exclude={"attempt"}), reports=reports, attempts=[*saved.get("attempts", []), str(work.attempt)])
    key = str(scene_id)
    session.state = {**session.state, key: {**session.state.get(key, {}), "rgb": project_data}}
    course = UUID(document["course_metadata"]["course_id"])
    trace_id = await trace_recorder.start(
        trace_type="classroom", source_service="learner-service", operation="project.rgb",
        actor_id=actor, actor_type="student", course_id=course, scene_id=scene_id,
        course_version_id=session.course_version_id,
    )
    chapter = next(item for item in document["curriculum"]["chapters"] if item["id"] == scene["chapter_id"])
    await observe(db, session=session, course=course, concept=chapter, scene=scene["id"], trace=trace_id,
                  kind="project", score=float(report["passed"]),
                  detail={"task_id": report["milestone"], "phase": "practice", "attempt_id": str(work.attempt)})
    await db.commit()
    await trace_recorder.success(trace_id=trace_id, output_json=report)
    return project_data
