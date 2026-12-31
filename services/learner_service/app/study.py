import asyncio
import json
from datetime import UTC, datetime, timedelta
from services.learner_service.app.evaluation import delayed_ready, run_summary
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from services.generation_service.app.models import LearningJob
from services.agent_service.app.main import own_session
from services.agent_service.app.models import ClassroomSession
from services.course_service.app.api.routes.content import current_user_id
from services.course_service.app.db.session import get_db
from services.course_service.app.models.course import Course, CourseVersion, Scene, ScenePayload
from services.course_service.app.models.trace import Trace, TraceEvent
from services.course_service.app.services.scene_revision import ContentLocale
from services.course_service.app.tracing.recorder import trace_recorder
from services.generation_service.app.graph import QuizCheck
from services.generation_service.app.skill_prompts import read_skill
from services.harness_runtime.app.models import AgentRun
from services.harness_runtime.app.providers import complete
from services.learner_service.app.learning import observe
from services.learner_service.app.space import router as space_router
from services.learner_service.app.models import (
    LearningEvent,
    ReviewCard,
    StudentConceptMastery,
    StudyNote,
)

router = APIRouter()
router.include_router(space_router)


class Note(BaseModel):
    body: str


@router.get("/classrooms/{session_id}/note")
async def get_note(session_id: UUID, actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    session = await own_session(db, session_id, actor)
    note = await db.get(StudyNote, (actor, session.course_version_id))
    return {"body": note.body if note else ""}


@router.get("/classrooms/{session_id}/summary")
async def summary(session_id: UUID, actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    session = await own_session(db, session_id, actor)
    seconds = await db.scalar(text("SELECT coalesce(sum(seconds),0) FROM classroom_activity WHERE session_id=:sid"),
                              {"sid": session_id})
    rows = await db.execute(select(LearningEvent, StudentConceptMastery, Scene.title)
        .join(Scene, Scene.id == LearningEvent.scene_id)
        .join(StudentConceptMastery, (StudentConceptMastery.course_id == LearningEvent.course_id)
              & (StudentConceptMastery.concept_key == LearningEvent.concept_key)
              & (StudentConceptMastery.student_id == actor))
        .where(LearningEvent.session_id == session.id, LearningEvent.student_id == actor)
        .order_by(LearningEvent.created_at.desc()))
    concepts = {}
    passed = attempts = 0
    for event, skill, title in rows:
        attempts += 1
        passed += int(event.score >= .8)
        concepts.setdefault(event.concept_key, {"title":skill.title, "mastery":skill.snapshot["mastery"],
                            "scene":event.scene_id, "lesson":title})
    return {"seconds":seconds, "attempts":attempts, "passed":passed,
            "concepts":sorted(concepts.values(),key=lambda item:item["mastery"])}


@router.post("/classrooms/{session_id}/note")
async def save_note(session_id: UUID, note: Note, actor: UUID = Depends(current_user_id),
                    db: AsyncSession = Depends(get_db)):
    session = await own_session(db, session_id, actor)
    version = session.course_version_id
    if note.body.strip():
        await db.execute(insert(StudyNote).values(student_id=actor, version_id=version, body=note.body)
                         .on_conflict_do_update(index_elements=["student_id", "version_id"],
                                                set_={"body": note.body, "updated_at": func.now()}))
    else:
        await db.execute(delete(StudyNote).where(StudyNote.student_id == actor, StudyNote.version_id == version))
    await db.commit()
    return note


@router.get("/study/report")
async def report(actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    records = await db.execute(select(StudentConceptMastery, Course.title).join(Course).where(
        StudentConceptMastery.student_id == actor).order_by(StudentConceptMastery.updated_at.desc()))
    concepts = {}
    today = datetime.now(UTC).date()
    for row, title in records:
        data = row.snapshot
        delay = 1 if data["recent_errors"] else 3 if data["mastery"] < .75 else 7
        due = row.updated_at.date() + timedelta(days=delay)
        concepts[row.course_id, row.concept_key] = {"course": title, "title": row.title, "mastery": data["mastery"],
                         "attempts": data["attempts"], "due": due, "days": (due - today).days}
    notes = await db.execute(select(StudyNote, CourseVersion.version_no, Course.title)
                             .join(CourseVersion, CourseVersion.id == StudyNote.version_id)
                             .join(Course, Course.id == CourseVersion.course_id).where(StudyNote.student_id == actor)
                             .order_by(StudyNote.updated_at.desc()))
    history = await db.execute(select(LearningEvent, Scene, ScenePayload).join(Scene, Scene.id == LearningEvent.scene_id)
                               .join(ScenePayload, ScenePayload.scene_id == Scene.id)
                               .where(LearningEvent.student_id == actor).order_by(LearningEvent.created_at.desc()))
    cards = await db.scalars(select(ReviewCard).join(LearningEvent).where(LearningEvent.student_id == actor)
                             .order_by(ReviewCard.created_at))
    cards=list(cards)
    latest = {card.event_id: card for card in cards}
    delayed={c.event_id for c in cards if c.content.get("delayed")}
    errors = []
    phases = {}
    for event, scene, payload in history:
        target = concepts.get((event.course_id, event.concept_key))
        if target and "scene" not in target:
            target.update(scene=scene.id, version=scene.version_id)
        phase = event.detail.get("phase", event.kind)
        bucket = phases.setdefault(phase, {"total": 0, "passed": 0})
        bucket["total"] += 1
        bucket["passed"] += int(event.score >= .8)
        if event.kind == "quiz" and event.score < .8:
            question = next(q for q in payload.payload_json["questions"] if q["id"] == event.detail["question_id"])
            card = latest.get(event.id)
            errors.append({"id": event.id, "title": scene.title, "question": question["stem"],
                           "answer": selected(question, event.detail["answer"]), "date": event.created_at.date(),
                           "delay_ready": event.id not in delayed and delayed_ready(event.created_at,datetime.now(UTC)),
                           "card": present(card) if card else None})
    return {"concepts": sorted(concepts.values(), key=lambda c: (c["days"], c["mastery"])), "phases": phases,
            "errors": errors, "notes": [{"version": note.version_id, "version_no": version_no, "course": title, "body": note.body}
                                        for note, version_no, title in notes]}


def selected(question, answer):
    options = question["options"]
    values = answer if isinstance(answer, list) else [answer]
    return ", ".join(options[int(v)] if options and str(v).isdigit() and int(v) < len(options)
                     else str(v) for v in values)


class Transfer(QuizCheck):
    diagnosis: str = Field(min_length=1)
    correction: str = Field(min_length=1)


def present(card):
    fields = ["question","options"]
    if not card.content.get("delayed") or card.choice is not None:
        fields.extend(["diagnosis","correction"])
    if card.choice is not None:
        fields.extend(["correct_option", "explanation"])
    return {"delayed":bool(card.content.get("delayed")), "id": card.id, "choice": card.choice, "correct": card.correct,
            **{key: card.content[key] for key in fields}}


@router.post("/study/errors/{event_id}/practice")
async def practice(event_id: UUID, locale: ContentLocale, actor: UUID = Depends(current_user_id),
                   db: AsyncSession = Depends(get_db), delayed: bool = False):
    event = await db.get(LearningEvent, event_id)
    if not event or event.student_id != actor or event.kind != "quiz" or event.score >= .8:
        raise HTTPException(404, "Learning event not found")
    if delayed and not delayed_ready(event.created_at, datetime.now(UTC)):
        raise HTTPException(409,"Wait 24 hours after the original attempt")
    prior=list(await db.scalars(select(ReviewCard).where(ReviewCard.event_id==event_id)))
    for existing in prior:
        if existing.choice is None or delayed and existing.content.get("delayed"):
            return present(existing)
    payload = await db.get(ScenePayload, event.scene_id)
    question = next(q for q in payload.payload_json["questions"] if q["id"] == event.detail["question_id"])
    classroom = await db.get(ClassroomSession,event.session_id)
    lesson = await db.get(LearningJob,classroom.course_version_id)
    await db.commit()
    skills = ["misconception-analysis", "exercise-generation", "learning-assessment"]
    trace = await trace_recorder.start(trace_type="learning", source_service="learner-service",
        operation="review.generate", actor_id=actor, course_id=event.course_id, scene_id=event.scene_id,
        input_json={"skills": skills, "event": str(event_id)})
    try:
        content = await complete("\n".join(read_skill(name) for name in skills) +
            f" Write in {locale}. Test the same concept in a different situation, without hints. Never repeat earlier questions. Return JSON with schema {Transfer.model_json_schema()}",
            {"original": question, "previous":[c.content["question"] for c in prior[-5:]], "selected": selected(question, event.detail["answer"]),
             "learner_level":lesson.spec.get("level") if lesson else None},
            structured=True, actor_id=actor, trace_id=trace, task="review")
        generated=Transfer.model_validate_json(content).model_dump()
        await db.get(LearningEvent,event_id,with_for_update=True)
        existing_cards=await db.scalars(select(ReviewCard).where(ReviewCard.event_id==event_id))
        seen={question["stem"].strip().casefold()}
        for existing in existing_cards:
            if existing.choice is None or delayed and existing.content.get("delayed"):
                await db.commit()
                await trace_recorder.success(trace_id=trace,output_json={"existing":str(existing.id)})
                return present(existing)
            seen.add(existing.content["question"].strip().casefold())
        if generated["question"].strip().casefold() in seen:
            raise HTTPException(422,"Repeated exercise. Generate a different question.")
        card = ReviewCard(event_id=event_id, content={**generated,"delayed":delayed})
        db.add(card)
        await db.commit()
        await trace_recorder.success(trace_id=trace, output_json={"card": str(card.id)})
        return present(card)
    except Exception as exc:
        await trace_recorder.failure(trace_id=trace, error=exc)
        raise


@router.post("/study/practice/{card_id}")
async def grade(card_id: UUID, choice: int, actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    row = (await db.execute(select(ReviewCard, LearningEvent, ClassroomSession).join(
        LearningEvent, ReviewCard.event_id == LearningEvent.id).join(
        ClassroomSession, ClassroomSession.id == LearningEvent.session_id).where(
        ReviewCard.id == card_id, LearningEvent.student_id == actor).with_for_update(of=ReviewCard))).first()
    if not row:
        raise HTTPException(404, "Exercise not found")
    card, event, session = row
    if card.choice is not None:
        return present(card)
    if not 0 <= choice < len(card.content["options"]):
        raise HTTPException(422, "Select a valid answer option")
    card.choice = choice
    card.correct = choice == card.content["correct_option"]
    concept = await db.get(StudentConceptMastery, (actor, event.course_id, event.concept_key))
    trace = await trace_recorder.start(trace_type="classroom", source_service="learner-service",
        operation="review.submit", actor_id=actor, course_id=event.course_id,
        scene_id=event.scene_id, input_json={"card": str(card_id)})
    await observe(db, session=session, course=event.course_id, concept={"title": concept.title},
                  scene=str(event.scene_id), trace=trace, kind="review", score=float(card.correct),
                  detail={"question_id": event.detail["question_id"], "answer": card.content["options"][choice],
                          "phase": "delayed" if card.content.get("delayed") else "transfer",
                          "delay_seconds":int((datetime.now(UTC)-event.created_at).total_seconds()),
                          "origin":event.detail.get("origin"), "after_trace_id": str(event.trace_id),
                          "misconception": card.content["diagnosis"]})
    await db.commit()
    await trace_recorder.success(trace_id=trace, output_json={"correct": card.correct})
    return present(card)


async def learning_comparison(db, actor):
    rows = await db.execute(text("""
        WITH attempts AS (
          SELECT trace_id, session_id, concept_key, scene_id, kind, detail->>'phase' AS phase,
                 detail->>'after_trace_id' AS previous, min(created_at) AS submitted, avg(score) AS score,
                 array_agg(detail->>'question_id') AS questions
          FROM learning_events
          WHERE student_id=:actor AND detail->>'origin' IS DISTINCT FROM 'scripted'
          GROUP BY trace_id, session_id, concept_key, scene_id, kind, detail->>'phase', detail->>'after_trace_id'
        ), ranked AS (
          SELECT p.*, row_number() OVER (
            PARTITION BY session_id, concept_key, phase ORDER BY submitted, trace_id
          ) AS occurrence
          FROM attempts p WHERE phase IN ('retest','transfer') AND previous IS NOT NULL
        ), results AS (
          SELECT CASE WHEN t.operation != 'classroom.turn' THEN 'practice'
                      WHEN coalesce((t.output_json->>'recall_count')::int,
                          jsonb_array_length(t.output_json->'recall'),0)>0 THEN 'matched'
                      ELSE 'unmatched' END AS cohort, p.score, baseline.score AS initial
          FROM ranked p
          JOIN traces t ON t.id::text=p.previous AND t.actor_id=:actor AND t.status='success'
          LEFT JOIN LATERAL (
             SELECT b.score FROM attempts b
             WHERE b.session_id=p.session_id AND b.concept_key=p.concept_key
             AND b.submitted<t.started_at AND b.scene_id<>p.scene_id
             AND b.phase='independent' AND b.kind='quiz' AND NOT (b.questions && p.questions)
             ORDER BY b.submitted DESC LIMIT 1
          ) baseline ON t.operation='classroom.turn'
          WHERE p.occurrence=1 AND t.started_at<p.submitted
        )
        SELECT cohort,count(*) AS n,avg(score) AS mean_score,count(initial) AS pairs,
               avg(score-initial) AS gain FROM results GROUP BY cohort ORDER BY cohort
    """), {"actor":actor})
    return [dict(row) for row in rows.mappings()]


@router.get("/study/metrics")
async def metrics(trace_id: UUID | None = None, actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    query = select(Trace, AgentRun).join(AgentRun, AgentRun.id == Trace.id).where(AgentRun.owner_id == actor)
    if trace_id:
        query = query.where(Trace.id == trace_id)
    runs = list(await db.execute(query.order_by(Trace.started_at.desc()).limit(50)))
    ids = [trace.id for trace, _ in runs]
    steps = {key: [] for key in ids}
    calls = {key: [] for key in ids}
    for key, node, kind, at in await db.execute(select(TraceEvent.trace_id, TraceEvent.node, TraceEvent.event_type, TraceEvent.created_at).where(
            TraceEvent.trace_id.in_(ids)).order_by(TraceEvent.seq)):
        steps[key].append({"node": node or kind, "kind": kind, "at": at})
    for child in await db.scalars(select(Trace).where(Trace.parent_trace_id.in_(ids)).order_by(Trace.started_at)):
        result = child.output_json or {}
        calls[child.parent_trace_id].append({"operation": child.operation, "ms": child.latency_ms,
            "at": child.started_at, "type": child.trace_type, "service": child.source_service,
            "status": child.status, "tokens": result.get("tokens"), "model": result.get("model"),
            "source": (child.input_json or {}).get("source"), "cost": result.get("cost")})
    checks = {str(key):[] for key in ids}
    if ids:
        outcomes = await db.execute(select(LearningEvent.detail,LearningEvent.score).where(
            LearningEvent.student_id == actor,
            LearningEvent.detail["after_trace_id"].as_string().in_(list(checks)),
            LearningEvent.detail["phase"].as_string().in_(("retest","transfer"))
        ).order_by(LearningEvent.created_at, LearningEvent.trace_seq))
        for detail,score in outcomes:
            checks[detail["after_trace_id"]].append({"phase":detail["phase"],"score":score,
                "scripted":detail.get("origin")=="scripted"})
    turns = []
    for trace, run in runs:
        outcome = trace.output_json or {}
        turns.append({"id": trace.id, "at": trace.started_at, "status": run.status, "elapsed": trace.latency_ms,
                      "first": outcome.get("first_sentence_ms"), "speaker": outcome.get("speaker_id") or outcome.get("speaker"),
                      "recall_count":outcome.get("recall_count",len(outcome.get("recall",[]))),"adjustment":outcome.get("adjustment"),
                      "checks": checks[str(trace.id)], "teaching": outcome.get("teaching"), "signal":outcome.get("signal"),
                      "role_context":outcome.get("role_context",{}),
                      "director":outcome.get("director"), "handoff":outcome.get("handoff"),
                      "planning": outcome.get("planning"), "collaboration": outcome.get("collaboration"),
                      "history_chars": outcome.get("history_chars"), "response_source": outcome.get("response_source"),
                      "skills": outcome.get("skills", []), "reason": outcome.get("route_reason"),
                      "usage": run.usage, "limit": run.limits["tokens"], "steps": [s["node"] for s in steps[trace.id]], "timeline": steps[trace.id],
                      "calls": calls[trace.id], "question": run.state["event"].get("text") or run.state["event"]["kind"]})
    performance=run_summary(turns)
    reports = {"trials": [], "comparison": [], "benchmark": None} if trace_id else await asyncio.to_thread(read_reports)
    pages = []
    if not trace_id:
        events = await db.scalars(select(TraceEvent.payload_json).join(Trace, Trace.id==TraceEvent.trace_id)
            .where(Trace.actor_id==actor, TraceEvent.event_type=="generation.validation",
                   TraceEvent.payload_json.has_key("layout_quality"))
            .order_by(TraceEvent.created_at.desc()).limit(30))
        pages = [page for event in events if not event["errors"] for page in event["layout_quality"]]
    return {"learning": [] if trace_id else await learning_comparison(db,actor),
            "layout": pages,
            **reports,
            "turns": turns, "performance":performance, "success": performance["success"], "p95": performance["elapsed_ms"]["p95"],
            }


def read_reports():
    directory = Path(__file__).resolve().parents[3] / "eval/orchestration"

    def read(filename, default):
        path = directory / filename
        return json.loads(path.read_text(encoding="utf8")) if path.exists() else default

    return {"trials": read("trials.json", {"summary": []})["summary"],
            "comparison": read("model_results.json", []),
            "benchmark": read("study_results.json", None)}


