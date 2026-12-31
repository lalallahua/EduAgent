from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from services.agent_service.app.main import envelope, own_session, published_document, view
from services.agent_service.app.models import ClassroomEvent, ClassroomSession
from services.course_service.app.api.routes.content import current_user_id
from services.course_service.app.db.session import get_db
from services.course_service.app.models.course import Course, CourseVersion, Scene
from services.course_service.app.services.scene_revision import ContentLocale
from services.course_service.app.tracing.recorder import trace_recorder

router = APIRouter()


@router.get("/classrooms/courses/{version_id}/resume")
async def saved_progress(
    version_id: UUID, student: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db),
):
    message_count = select(func.count(ClassroomEvent.seq)).where(
        ClassroomEvent.session_id == ClassroomSession.id,
        or_(
            and_(ClassroomEvent.type == "agent.action", ClassroomEvent.payload["kind"].as_string().in_(("question", "debate"))),
            and_(ClassroomEvent.type == "student.action", ClassroomEvent.payload["kind"].as_string().in_(("ask", "debate")),
                 ClassroomEvent.payload["text"].as_string() != ""),
        ),
    ).correlate(ClassroomSession).scalar_subquery()
    result = (await db.execute(
        select(ClassroomSession, Course.title, message_count)
        .join(CourseVersion, CourseVersion.id == ClassroomSession.course_version_id)
        .join(Course, Course.id == CourseVersion.course_id)
        .where(ClassroomSession.student_id == student, ClassroomSession.course_version_id == version_id)
        .order_by(ClassroomSession.created_at.desc())
        .limit(1),
    )).one_or_none()
    if result is None:
        return None
    session, title, messages = result
    return {
        "id": session.id, "version_id": version_id, "title": title,
        "untouched": session.next_seq == 1 and not session.player_state and not session.state,
        "scene_index": session.scene_index, "status": session.status, "message_count": messages,
    }


class Navigation(BaseModel):
    direction: Literal["previous", "next", "chapter", "scene"]
    scene: UUID | None = None
    chapter: int | None = Field(default=None, ge=1)


@router.post("/classrooms/{session_id}/navigation")
async def navigate(
    session_id: UUID, change: Navigation, student: UUID = Depends(current_user_id),
    db: AsyncSession = Depends(get_db),
):
    session = await own_session(db, session_id, student, for_update=True)
    document = await published_document(db, session.course_version_id, student)
    count = len(document["scenes"])
    current_index = session.scene_index
    direction = -1 if change.direction == "previous" else 1
    index = min(count, max(0, current_index + direction))
    if change.direction == "scene":
        index = next((i for i, item in enumerate(document["scenes"]) if item["id"] == str(change.scene)), None)
        if index is None:
            raise HTTPException(404, "Scene not found")
    if change.direction == "chapter":
        chapters = document["curriculum"]["chapters"]
        if not change.chapter or change.chapter > len(chapters):
            raise HTTPException(404, "Chapter not available")
        target_chapter = chapters[change.chapter - 1]["id"]
        index = next(i for i, item in enumerate(document["scenes"]) if item["chapter_id"] == target_chapter)
    if index == current_index or (index == count and document.get('pending')):
        return {"session": view(session, document), "event": None}

    status = "completed" if index == count else "active"
    target = document["scenes"][index]["id"] if index < count else None
    payload = {"scene_index": index, "status": status, "direction": change.direction, "scene_id": target}
    trace_id = await trace_recorder.start(
        trace_type="classroom", source_service="agent-service", operation="classroom.navigate",
        actor_type="student", actor_id=student, course_id=UUID(document["course_metadata"]["course_id"]),
        course_version_id=session.course_version_id, scene_id=UUID(target) if target else None,
        input_json={"session_id": str(session_id), "from_scene_index": current_index, "direction": change.direction},
    )
    event = ClassroomEvent(
        session_id=session_id, seq=session.next_seq, type="scene.change",
        actor="student", payload=payload, trace_id=trace_id,
    )
    session.scene_index, session.status = index, status
    session.next_seq += 1
    db.add(event)
    await db.commit()
    await trace_recorder.success(trace_id=trace_id, output_json=payload)
    return {"session": view(session, document), "event": envelope(event)}


class PlayerPosition(BaseModel):
    scene_id: UUID
    locale: ContentLocale
    paragraph: int = Field(ge=0)
    seconds: float = Field(ge=0, allow_inf_nan=False)


@router.patch("/classrooms/{session_id}/player")
async def remember_position(
    session_id: UUID, position: PlayerPosition, student: UUID = Depends(current_user_id),
    db: AsyncSession = Depends(get_db),
):
    session = await own_session(db, session_id, student, for_update=True)
    scene_id = await db.scalar(select(Scene.id).where(
        Scene.id == position.scene_id, Scene.version_id == session.course_version_id,
        Scene.scene_type == "slide",
    ))
    if scene_id is None:
        raise HTTPException(404, "Slide not found")
    key = f"{scene_id}:{position.locale}"
    session.player_state = {
        **session.player_state, "language": position.locale, key: {"paragraph": position.paragraph, "seconds": position.seconds},
    }
    await db.commit()
    print(f"[learn.state] session={session_id} slot={key} paragraph={position.paragraph} seconds={position.seconds:.2f}", flush=True)
    return session.player_state[key]


class DataConsent(BaseModel):
    allowed: bool


@router.patch("/classrooms/{session_id}/data-consent")
async def data_consent(session_id: UUID, consent: DataConsent, student: UUID = Depends(current_user_id),
                       db: AsyncSession = Depends(get_db)):
    session = await own_session(db, session_id, student, for_update=True)
    session.player_state = {**session.player_state, "training_consent": consent.allowed}
    await db.commit()
    return {"allowed": consent.allowed}
