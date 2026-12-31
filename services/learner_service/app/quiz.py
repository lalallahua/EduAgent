from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from services.agent_service.app.main import own_session, published_document
from services.agent_service.app.classroom import grade_short_answer
from services.course_service.app.api.routes.content import current_user_id
from services.course_service.app.db.session import get_db
from services.course_service.app.services.scene_revision import ContentLocale
from services.course_service.app.tracing.recorder import trace_recorder
from services.learner_service.app.learning import assessment_context, observe

router = APIRouter()
PATH = "/classrooms/{session_id}/quizzes/{scene_id}"


class Attempt(BaseModel):
    attempt_id: UUID
    phase: str
    answers: dict[str, str | list[str]]
    locale: ContentLocale


def fresh():
    return {"attemptId": str(uuid4()), "state": {"phase": "draft", "answers": {}}}


async def get_quiz(db, session_id, scene_id, actor, *, write=False, require_current=False):
    session = await own_session(db, session_id, actor, for_update=write)
    document = await published_document(db, session.course_version_id, actor)
    scene = next((scene for scene in document["scenes"]
                  if scene["id"] == str(scene_id) and scene["type"] == "quiz"), None)
    if scene is None:
        raise HTTPException(404, "Quiz scene not found")
    if require_current and (session.status != "active" or document["scenes"][session.scene_index]["id"] != scene["id"]):
        raise HTTPException(409, "Open the quiz scene before submitting")
    return session, document, scene


@router.get(PATH)
async def get_attempt(session_id: UUID, scene_id: UUID, actor: UUID = Depends(current_user_id),
                      db: AsyncSession = Depends(get_db)):
    session, _, _ = await get_quiz(db, session_id, scene_id, actor)
    return session.state.get(str(scene_id), {}).get("quiz") or fresh()


@router.post(PATH)
async def save_attempt(session_id: UUID, scene_id: UUID, attempt: Attempt,
                       actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    session, document, scene = await get_quiz(
        db, session_id, scene_id, actor, write=True, require_current=attempt.phase == "submitted",
    )
    key = scene["id"]
    previous = session.state.get(key, {})
    saved = previous.get("quiz")
    attempt_id = str(attempt.attempt_id)
    if saved and saved["attemptId"] != attempt_id:
        raise HTTPException(409, "A newer quiz attempt is active")
    trace = None
    if attempt.phase == "retry":
        saved = fresh()
    elif saved and saved["state"]["phase"] == "reviewed":
        return {**saved, "miss_streak":previous.get("miss_streak",0)}
    elif attempt.phase == "draft":
        saved = {"attemptId": attempt_id, "state": {"phase": "draft", "answers": attempt.answers}}
    elif attempt.phase == "submitted":
        saved, trace = await score_attempt(db, session, document, scene, previous, attempt, actor)
        missed = any(not r["correct"] for r in saved["state"]["results"])
        previous = {**previous, "miss_streak":previous.get("miss_streak",0)+1 if missed else 0, "answered": {r["questionId"]: r["correct"] for r in saved["state"]["results"]},
                    "attempts": previous.get("attempts", 0) + 1}
    else:
        raise HTTPException(422, "Unknown quiz phase")
    session.state = {**session.state, key: {**previous, "quiz": saved}}
    await db.commit()
    if trace:
        await trace_recorder.success(trace_id=trace, output_json={"attempt_id": attempt_id})
    return {**saved, "miss_streak":previous.get("miss_streak",0)}


def next_activity(scenes, scene, passed, mastery):
    chapter = [s for s in scenes if s["chapter_id"] == scene["chapter_id"]]
    current = chapter.index(scene)
    if not passed:
        targets = [s for s in chapter[:current] if s["type"]=="slide"]
        mode = "review"
        if targets and mastery["attempts"]>1:
            targets = targets[-1:]
    elif mastery["mastery"] >= .7 and not mastery["recent_errors"]:
        targets = [s for s in chapter[current+1:] if (s["payload"].get("feedback_policy") or {}).get("learning_phase")=="transfer"]
        mode = "transfer"
    else:
        targets = [s for s in chapter[current+1:] if s["type"] in {"pbl","quiz"}]
        mode = "practice"
    if not targets:
        return None
    return {"mode":mode,"scene":targets[0]["id"],"title":targets[0]["title"]}


async def score_attempt(db, session, document, scene, previous, attempt, actor):
    questions = [q for q in scene["payload"]["questions"] if q["answer"] is not None]
    if not questions or {q["id"] for q in questions} != attempt.answers.keys():
        raise HTTPException(422, "Answer each question before submitting")
    results = []
    mistakes = {}
    for q in questions:
        answer = attempt.answers[q["id"]]
        options = q["options"]
        expected = q["answer"] if isinstance(q["answer"], list) else [q["answer"]]
        item = {"questionId": q["id"], "explanation": (q["rubric"] or {}).get("explanation")}
        if options:
            selected = answer if isinstance(answer, list) else [answer]
            indices = [index for index in range(len(options)) if str(index) in selected]
            if not indices or len(indices) != len(selected):
                raise HTTPException(422, "Select a valid answer option")
            chosen = [options[index] for index in indices]
            correct = set(chosen) == set(expected)
            misconception = q["stem"] + " · " + " / ".join(chosen)
            item["answer"] = [str(index) for index, option in enumerate(options) if option in expected]
            earned = float(correct)
        else:
            if not isinstance(answer, str) or not answer.strip():
                raise HTTPException(422, "Enter an answer")
            earned = float(any(value.strip().casefold() == answer.strip().casefold() for value in expected))
            if not earned:
                graded = await grade_short_answer(q, answer, attempt.locale, str(actor))
                earned = graded["score"]
                item["aiComment"] = graded["comment"]
            correct = earned >= 0.8
            misconception = q["stem"]
        mistakes[q["id"]] = misconception
        results.append({**item, "correct": correct, "status": "correct" if correct else "incorrect", "earned": earned})

    course = UUID(document["course_metadata"]["course_id"])
    trace = await trace_recorder.start(trace_type="classroom", source_service="learner-service",
                                      operation="quiz.submit", actor_type="student", actor_id=actor,
                                      course_id=course, course_version_id=session.course_version_id,
                                      scene_id=UUID(scene["id"]), input_json={"session_id": str(session.id)})
    chapter = next(item for item in document["curriculum"]["chapters"] if item["id"] == scene["chapter_id"])
    context = await assessment_context(db, session.id, scene, repeated=previous.get("attempts", 0) > 0)
    for index, result in enumerate(results):
        change = await observe(db, session=session, course=course, concept=chapter, scene=scene["id"], trace=trace,
                      kind="quiz", score=result["earned"], detail={
                          "question_id": result["questionId"], "answer": attempt.answers[result["questionId"]],
                          "misconception": mistakes[result["questionId"]],
                          "attempt_id": str(attempt.attempt_id), **context, "locale": attempt.locale,
                      }, trace_seq=100 + index)
    next_step = next_activity(document["scenes"], scene, all(r["correct"] for r in results), change["after"])
    return {"attemptId": str(attempt.attempt_id), "state": {"phase": "reviewed", "next":next_step,
                                                          "answers": attempt.answers, "results": results}}, trace
