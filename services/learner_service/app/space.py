from collections import defaultdict
from datetime import datetime, UTC
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from services.generation_service.app.models import LearningJob
from services.agent_service.app.main import own_session
from services.course_service.app.api.routes.content import current_user_id
from services.course_service.app.db.session import get_db
from services.course_service.app.models.course import Chapter, Course, CourseVersion, Scene, ScenePayload
from services.course_service.app.services.public_catalog import audience
from services.learner_service.app.learning import concept_key
from services.learner_service.app.models import StudentConceptMastery
from services.course_service.app.services.scene_revision import ContentLocale
from services.knowledge_service.app.models.knowledge import Material
from services.knowledge_service.app.services.access import readable_material

router = APIRouter(prefix="/study")


class Preferences(BaseModel):
    ui: ContentLocale
    language: ContentLocale
    speed: float = Field(ge=0.5, le=2)
    continuous: bool


@router.get("/preferences", response_model=Preferences | None)
async def preferences(actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    return await db.scalar(text("SELECT settings FROM learner_preferences WHERE actor=:actor"), {"actor": actor})


@router.put("/preferences")
async def save_preferences(settings: Preferences, actor: UUID = Depends(current_user_id),
                           db: AsyncSession = Depends(get_db)):
    await db.execute(text("""INSERT INTO learner_preferences VALUES (:actor, CAST(:settings AS jsonb))
        ON CONFLICT (actor) DO UPDATE SET settings=excluded.settings"""),
        {"actor": actor, "settings": settings.model_dump_json()})
    await db.commit()
    return settings


class Activity(BaseModel):
    seconds: int = Field(ge=0, le=60)


@router.post("/activity/{session_id}")
async def activity(session_id: UUID, body: Activity, actor: UUID = Depends(current_user_id),
                   db: AsyncSession = Depends(get_db)):
    await own_session(db, session_id, actor)
    await db.execute(text("""INSERT INTO classroom_activity(session_id,day,seconds)
        VALUES (:session, (now() AT TIME ZONE 'Asia/Shanghai')::date, :seconds)
        ON CONFLICT(session_id,day) DO UPDATE SET seconds=classroom_activity.seconds + excluded.seconds,
        last_seen=now()"""), {"session": session_id, "seconds": body.seconds})
    await db.commit()
    return {"seconds": body.seconds}


@router.get("/history")
async def history(actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    days = defaultdict(int)
    totals = defaultdict(int)
    for sid, day, seconds in await db.execute(text("""
        SELECT session_id, day, seconds FROM classroom_activity a
        JOIN classroom_sessions s ON s.id=a.session_id WHERE s.student_id=:actor"""), {"actor": actor}):
        totals[sid] += seconds
        days[day.isoformat()] += seconds
    # The generation worker creates an empty session in advance. It is not a visit.
    rows = await db.execute(text("""
        WITH visits AS (
            SELECT s.id, s.course_version_id AS version, s.scene_index, s.status, s.teacher_style,
                s.player_state, c.id AS course, c.title, greatest(s.updated_at, a.seen) AS seen
            FROM classroom_sessions s
            JOIN course_versions v ON v.id=s.course_version_id
            JOIN courses c ON c.id=v.course_id
            LEFT JOIN (SELECT session_id, max(last_seen) seen FROM classroom_activity GROUP BY session_id) a
              ON a.session_id=s.id
            WHERE s.student_id=:actor AND (a.seen IS NOT NULL OR s.next_seq>1 OR s.player_state<>'{}'::jsonb OR s.state<>'{}'::jsonb)
        ), ordered AS (
            SELECT sc.version_id, sc.id, sc.title, ch.title AS chapter, sc.scene_type,
                row_number() OVER w - 1 AS position, count(*) OVER(PARTITION BY sc.version_id) AS total,
                count(*) FILTER(WHERE sc.scene_type='slide') OVER w AS page
            FROM scenes sc JOIN chapters ch ON ch.id=sc.chapter_id
            WHERE sc.version_id IN (SELECT version FROM visits)
            WINDOW w AS (PARTITION BY sc.version_id ORDER BY ch.order_no, sc.order_no)
        )
        SELECT v.*, o.id AS scene, o.title AS lesson, o.chapter, o.total,
               CASE WHEN o.scene_type='slide' THEN o.page END AS page
        FROM visits v LEFT JOIN ordered o ON o.version_id=v.version AND o.position=least(v.scene_index,o.total-1)
        ORDER BY v.seen DESC"""), {"actor": actor})
    visits = []
    for row in rows.mappings():
        data = dict(row)
        state = data.pop("player_state")
        data["positions"] = {code: state[f"{row.scene}:{code}"] for code in ("zh-CN","en")
                             if f"{row.scene}:{code}" in state}
        visits.append({**data, "seconds": totals[row.id]})
    return {"visits": visits, "days": days}


@router.get("/materials")
async def options(actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    rows = await db.execute(select(Material.id, Material.original_filename, Material.course_id)
        .where(readable_material(actor), Material.status == "ready").order_by(Material.updated_at.desc()))
    return [{"id": key, "title": name, "course": course} for key, name, course in rows]


def chapter_path(chapters, mastery):
    nodes = []
    for number, chapter in enumerate(chapters, 1):
        state = mastery.get(chapter["key"])
        deps = chapter.get("prerequisites", [number - 1] if number > 1 else [])
        nodes.append({
            **chapter, "number": number, "needs": deps, "explicit": "prerequisites" in chapter,
            "ready": all(nodes[n-1]["mastered"] for n in deps),
            "mastery": state["mastery"] if state else None,
            "errors": len(state["recent_errors"]) if state else 0,
            "priority": (1.0 if not state else 1-state["mastery"] + .8*bool(state["recent_errors"])
                         + .4*min(1,state.get("age",0)/14)),
            "mastered": bool(state and state["mastery"] >= .7 and not state["recent_errors"]),
        })
    candidates = [n for n in nodes if n["available"] and n["ready"] and not n["mastered"]]
    target = max(candidates, key=lambda n: n["priority"], default=None)
    return nodes, target["number"] if target else None


@router.get("/paths")
async def paths(actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    versions = list(await db.execute(select(Course, CourseVersion, LearningJob)
        .select_from(Course).join(CourseVersion, CourseVersion.course_id == Course.id)
        .outerjoin(LearningJob, LearningJob.id == CourseVersion.id)
        .where(CourseVersion.state == "published", audience(actor))
        .order_by(Course.updated_at.desc(), CourseVersion.version_no.desc())))
    mastery = defaultdict(dict)
    for entry in await db.scalars(select(StudentConceptMastery).where(StudentConceptMastery.student_id == actor)):
        mastery[entry.course_id][entry.concept_key] = {**entry.snapshot,"age":(datetime.now(UTC).date()-entry.updated_at.date()).days}
    chapters = defaultdict(dict)
    covers = {}
    for ch, scene, elements in await db.execute(
        select(Chapter, Scene, ScenePayload.payload_json["elements"]).select_from(Chapter)
        .join(Scene, Scene.chapter_id == Chapter.id).join(ScenePayload, ScenePayload.scene_id == Scene.id)
        .where(Chapter.version_id.in_([v.id for _, v, _ in versions]))
        .order_by(Chapter.order_no, Scene.order_no)):
        items = chapters[ch.version_id]
        items.setdefault(ch.id, {"id": str(ch.id), "title": ch.title, "scenes": []})["scenes"].append(
            {"id": scene.id, "type": scene.scene_type, "title": scene.title})
        if elements and scene.scene_type == "slide" and ch.version_id not in covers:
            covers[ch.version_id] = [{key: e[key] for key in ("text","x","y","width","height","fontSize","color","fill","type","equation","connector") if key in e}
                                     for e in elements[:30]]
    output = []
    for course, version, job in versions:
        ready = list(chapters[version.id].values())
        outline = job.outline["chapters"] if job else ready
        concepts = {c["id"]: c for c in version.generation_metadata.get("concepts", [])}
        entries = []
        for i, spec in enumerate(outline):
            concept = concepts.get(ready[i]["id"], {}) if i < len(ready) else {}
            title = spec["title"]
            entry = {"title": title, "key": concept_key(concept or spec), "objective": spec.get("objective", concept.get("objective", "")),
                     "skills": spec.get("concepts") or [concept.get("title", title)],
                     "available": i < len(ready), "scenes": ready[i]["scenes"] if i < len(ready) else []}
            if "prerequisites" in spec:
                entry["prerequisites"] = spec["prerequisites"]
            entries.append(entry)
        nodes, target = chapter_path(entries, mastery[course.id])
        output.append({"id": version.id, "course": course.id, "title": course.title, "description": course.description,
                       "version": version.version_no, "owned": course.owner_id == actor,
                       "public": not version.generation_metadata.get("personal"), "cover": covers.get(version.id),
                       "teacher": job.spec["teacher_style"] if job else None,
                       "language": job.spec["request"]["locale"] if job else None,
                       "nodes": nodes, "next": target})
    return output


@router.get("/map")
async def knowledge_map(actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    from .concepts import build_map
    courses=await paths(actor,db)
    await db.commit()
    return await build_map(actor,courses)
