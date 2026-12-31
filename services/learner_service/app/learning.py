from uuid import UUID

from sqlalchemy import func, or_, select, text
from sqlalchemy.dialects.postgresql import insert

from services.agent_service.app.models import ClassroomEvent
from services.course_service.app.models.course import Scene
from services.course_service.app.models.trace import Trace, TraceEvent
from services.learner_service.app.models import LearningEvent, StudentConceptMastery

PRIOR = {"mastery": 0.5, "confidence": 0.0, "attempts": 0, "successes": 0, "recent_errors": []}


def concept_key(concept: dict) -> str:
    return " ".join(concept["title"].casefold().split())


async def read_mastery(db, student, course, concept):
    item = await db.get(StudentConceptMastery, (student, UUID(str(course)), concept_key(concept)))
    if not item:
        # Carry the teaching signal across courses, not the grade.
        source = (await db.execute(text("""
            SELECT m.body, s.snapshot FROM learning_memories m
            JOIN student_concept_mastery s ON s.student_id=m.actor AND s.course_id=m.course AND s.concept_key=m.slot
            WHERE m.actor=:a AND m.course<>:c AND regexp_replace(m.slot, '^第[一二三四五六七八九十百0-9]+章[：: ]*|^chapter [0-9]+[ :.-]*', '') =
                  regexp_replace(:key, '^第[一二三四五六七八九十百0-9]+章[：: ]*|^chapter [0-9]+[ :.-]*', '') AND m.kind='progress'
              AND m.retired IS NULL AND m.expires>now()
              AND (jsonb_array_length(s.snapshot->'recent_errors')>0 OR s.snapshot->>'last_phase' IN ('transfer','retest'))
            ORDER BY m.updated DESC LIMIT 1
        """), dict(a=student,c=UUID(str(course)),key=concept_key(concept)))).first()
        if source:
            if source.snapshot.get("recent_errors"):
                return {**PRIOR,"cross_course":"gap","recent_errors":[{"misconception":source.body}]}
            if source.snapshot.get("last_phase") in {"transfer","retest"}:
                return {**PRIOR,"cross_course":"secure"}
        return dict(PRIOR)
    note = await db.scalar(text("""SELECT body FROM learning_memories
        WHERE actor=:a AND course=:c AND kind='progress' AND slot=:slot AND retired IS NULL AND expires>now()"""),
        dict(a=student, c=course, slot=concept_key(concept)))
    if not note:
        return dict(PRIOR)
    return {**item.snapshot, "recent_errors": [{"misconception": note}] if item.snapshot["recent_errors"] else []}


def update_estimate(before, score, detail, scene):
    """Discount assisted repetitions. Keep raw attempts independent of weighted evidence."""
    phase = detail.get("phase", "independent")
    weight = {"assisted":.25, "practice":.5, "retest":1.25, "transfer":1.5}.get(phase, 1.)
    key = detail.get("question_id") or detail.get("task_id") or scene
    errors = [e for e in before["recent_errors"] if e["item"] != key]
    if score < .8:
        errors.insert(0, {"item":key, "misconception":detail.get("misconception") or "Review the failed check",
                          "answer":detail.get("answer")})
    elif phase == "assisted":
        errors = before["recent_errors"]
    elif phase in ("retest","transfer"):
        # A fresh independent item can resolve the error targeted by the preceding intervention.
        target = detail.get("target_error")
        errors = [e for e in errors if e["item"] != target]
    mass = before.get("mass",before["attempts"]) + weight
    credit = before.get("credit",before["successes"]) + weight * score
    return {"mastery":round((1+credit)/(2+mass),4), "confidence":round(mass/(mass+3),4),
            "mass":mass, "credit":credit, "weight":weight, "last_phase":phase,
            "attempts":before["attempts"]+1, "successes":before["successes"]+score, "recent_errors":errors[:5]}


async def assessment_context(db, session_id, scene, *, repeated):
    """Both classroom turns and quiz forms use the same evidence of prior assistance."""
    if repeated:
        return {"phase": "assisted", "after_trace_id": None}
    same_scene = Trace.scene_id == UUID(scene["id"])
    help_event = (await db.execute(select(
        ClassroomEvent.trace_id, func.bool_or(same_scene).over().label("help_here"))
        .join(Trace, Trace.id == ClassroomEvent.trace_id)
        .join(Scene, Scene.id == Trace.scene_id)
        .where(ClassroomEvent.session_id == session_id, Scene.chapter_id == UUID(scene["chapter_id"]),
               or_(ClassroomEvent.type == "whiteboard.action",
                   (ClassroomEvent.type == "agent.action") &
                   ClassroomEvent.payload["kind"].as_string().in_(
                       ("question", "remediate", "review", "explain", "debate"))))
        .order_by(ClassroomEvent.seq.desc()).limit(1))).first()
    phase = (scene["payload"].get("feedback_policy") or {}).get("learning_phase")
    if help_event and (help_event.help_here or not phase):
        phase = "assisted"
    linked = help_event and phase in {"retest", "transfer"}
    return {"phase": phase or "independent", "after_trace_id": str(help_event.trace_id) if linked else None}


async def observe(db, *, session, course, concept, scene, trace, kind, score, detail, trace_seq=100):
    key = concept_key(concept)
    course_id = UUID(str(course))
    await db.execute(insert(StudentConceptMastery).values(
        student_id=session.student_id, course_id=course_id, concept_key=key,
        title=concept["title"], snapshot=PRIOR,
    ).on_conflict_do_nothing())
    item = await db.scalar(select(StudentConceptMastery).where(
        StudentConceptMastery.student_id == session.student_id,
        StudentConceptMastery.course_id == course_id, StudentConceptMastery.concept_key == key,
    ).with_for_update())
    # A new assessment starts a fresh estimate once the learning projection expires.
    # Keep the original event history for reports.
    active = await db.scalar(text("""SELECT 1 FROM learning_memories WHERE actor=:actor AND course=:course
        AND kind='progress' AND slot=:slot AND retired IS NULL AND expires>now()"""),
        dict(actor=session.student_id,course=course_id,slot=key))
    before = item.snapshot if active else PRIOR
    if detail.get("phase") in {"retest","transfer"} and before["recent_errors"]:
        target = detail.get("question_id") if kind == "review" else before["recent_errors"][0]["item"]
        detail = {**detail, "target_error":target}
    after = update_estimate(before, score, detail, str(scene))
    errors = after["recent_errors"]
    if score >= .8 and detail.get("phase") in ("retest","transfer") and not errors:
        await db.execute(text("""UPDATE learning_memories SET retired=now(),embedding=null
            WHERE actor=:actor AND course=:course AND kind='misconception' AND slot=:slot AND retired IS NULL"""),
            dict(actor=session.student_id,course=course_id,slot=key))
    after["trajectory"] = [*before.get("trajectory",[])[-5:], {
        "phase":detail.get("phase"), "score":score, "mastery":after["mastery"], "errors":len(errors)}]
    item.snapshot = after
    from .memory import remember
    await remember(db,session.student_id,course_id,UUID(str(scene)),concept["title"],"progress",key,
                   errors[0]["misconception"] if errors else concept["title"],"assessment")
    event = LearningEvent(
        session_id=session.id, course_id=course_id, student_id=session.student_id, scene_id=UUID(str(scene)),
        trace_id=trace, trace_seq=trace_seq, concept_key=key, kind=kind, score=score,
        detail={**detail, "weight":after["weight"], "mastery_before": before["mastery"], "mastery_after": after["mastery"]},
    )
    db.add(event)
    await db.flush()
    payload = {"learning_event_id": str(event.id), "concept": item.title, "before": before,
               "after": after, "mastery_delta": round(after["mastery"] - before["mastery"], 4)}
    db.add(TraceEvent(trace_id=trace, seq=trace_seq, node="student_model",
                      event_type="learning.mastery_delta", payload_json=payload))
    return payload
