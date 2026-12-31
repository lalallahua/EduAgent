import asyncio
import re
from asyncio import CancelledError
from datetime import UTC, datetime
from time import monotonic
from typing import Literal
from uuid import UUID

from eduagent_course_dsl.actions import compile_sequence
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from services.generation_service.app.models import LearningJob
from services.agent_service.app.context import project_context
from services.agent_service.app.graph import STEPS, StudentAction, classroom_pedagogy_graph, next_node
from services.agent_service.app.intent import classroom_intent
from services.agent_service.app.models import ClassroomEvent, ClassroomSession
from services.agent_service.app.classroom import live_events
from services.agent_service.app.teaching import TeacherStyle
from services.generation_service.app.self_study import teaching_direction
from services.course_service.app.api.routes.content import current_user_id
from services.course_service.app.db.session import get_db
from services.course_service.app.models.course import Course, CourseVersion, Scene, ScenePayload
from services.course_service.app.services.course_document import assemble_course_document
from services.course_service.app.services.public_catalog import audience, browse_courses
from services.course_service.app.services.scene_revision import ContentLocale
from services.course_service.app.services.workflow_stream import event_stream, sse
from services.course_service.app.tracing.recorder import trace_recorder
from services.generation_service.app.localization import localized_snapshot
from services.harness_runtime.app import runtime
from services.harness_runtime.app.evaluation_models import EvalRun, Rollout
from services.harness_runtime.app.models import AgentRun
from services.knowledge_service.app.models.knowledge import Asset, EvidenceRef, Material
from services.knowledge_service.app.services.access import readable_material
from services.knowledge_service.app.services.storage import object_storage
from services.learner_service.app.learning import assessment_context, observe, read_mastery
from services.learner_service.app.models import StudentConceptMastery

app = FastAPI(title="EduAgent Agent Service")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "agent-service"}


class StartClassroom(BaseModel):
    version_id: UUID
    teacher_style: TeacherStyle = "guided"


async def published_document(db, version_id, student_id):
    row = (await db.execute(
        select(Course).join(CourseVersion, CourseVersion.course_id == Course.id)
        .where(CourseVersion.id == version_id, CourseVersion.state == "published", audience(student_id)),
    )).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Published course version not found")
    document = await assemble_course_document(
        db, course_id=row.id, version_id=version_id, owner_id=row.owner_id,
    )
    content = document.model_dump(mode="json")
    # Read published RGB versions without rewriting their immutable payloads.
    for scene in content["scenes"]:
        rubric = scene["payload"].get("rubric") or {}
        if rubric.get("runtime") == "openmaic-rgb":
            rubric["runtime"] = "eduagent-rgb"
    ids = [UUID(item["evidence_id"]) for item in content["evidence_manifest"]]
    allowed = (await db.scalars(select(EvidenceRef.id).join(Material, Material.id == EvidenceRef.material_id)
                                .where(EvidenceRef.id.in_(ids), readable_material(student_id)))).all() if ids else []
    available = {str(value) for value in allowed}
    content["evidence_manifest"] = [source for source in content["evidence_manifest"]
                                    if source.get("source_url") or source["evidence_id"] in available]
    job = await db.get(LearningJob, version_id)
    pending = job is not None and len(content["curriculum"]["chapters"]) < len(job.outline["chapters"])
    spec = job.spec if job else {}
    return {**content, "owner_id": str(row.owner_id), "pending": pending,
            "language":spec.get("request",{}).get("locale"), "interactive":spec.get("interactive",any(s["type"]=="interactive" for s in content["scenes"])),
            "level":spec.get("level"), "course_teacher":spec.get("teacher_style")}


def student_scene(scene: dict, answered: dict | None = None) -> dict:
    if scene["type"] == "pbl" and (scene["payload"].get("rubric") or {}).get("workspace"):
        payload = scene["payload"]
        return {**scene,"payload":{**payload,"rubric":{**payload["rubric"],"workspace":{"enabled":True}}}}
    if scene["type"] != "quiz":
        return scene
    return {**scene, "payload": {"learning_phase": (scene["payload"].get("feedback_policy") or {}).get("learning_phase"),
                                "questions": [
        {**{key: q[key] for key in ("id", "type", "stem", "options")},
         **({"explanation": (q["rubric"] or {}).get("explanation")} if (answered or {}).get(q["id"]) else {})}
        for q in scene["payload"]["questions"]
    ]}}


from services.agent_service.app.initiatives import intervention, destinations as classroom_destinations


def view(session, document):
    slides = [scene for scene in document["scenes"] if scene["type"] == "slide"]
    prompt = None
    destinations = {}
    if session.status=="active":
        chapter = document["scenes"][session.scene_index].get("chapter_id")
        for item in document["scenes"]:
            if item.get("chapter_id")==chapter and item["type"] in {"interactive","pbl","slide"}:
                destinations.setdefault(item["type"],item["id"])
    if document.get("interactive") and session.status=="active":
        current = document["scenes"][session.scene_index]
        remaining = [s for s in document["scenes"][session.scene_index+1:]
                     if s["chapter_id"] == current["chapter_id"]]
        if current["type"]=="slide" and not any(s["type"]=="slide" for s in remaining):
            prompt = next((s["payload"]["topic"] for s in remaining if s["type"]=="discussion"),None)
    return {
        "id": str(session.id), "title": document["course_metadata"]["title"],
        "version_id": str(session.course_version_id), "status": session.status,
        "scene_index": session.scene_index, "scene_count": len(document["scenes"]), "pending": document.get("pending", False),
        "scene": student_scene(document["scenes"][session.scene_index]) if session.status == "active" else None,
        "slides": [{"id": scene["id"], "title": scene["title"], "page": index}
                   for index, scene in enumerate(slides, 1)],
        "initiative":intervention(document,session.scene_index,session.state.get(current["id"],{})) if document.get("interactive") and session.status=="active" else None,
        "destinations":destinations, "interactive": document.get("interactive",False), "reflection":prompt, "language":document.get("language"),
        "progress": session.state, "player_state": session.player_state, "teacher_style": session.teacher_style, "last_seq": session.next_seq - 1,
    }


async def own_session(db, session_id, student_id, *, for_update=False):
    session = await db.get(ClassroomSession, session_id, with_for_update=for_update)
    if session is None or session.student_id != student_id:
        raise HTTPException(404, "Classroom not found")
    return session


def envelope(event: ClassroomEvent):
    return {
        "session_id": event.session_id, "seq": event.seq, "type": event.type,
        "actor": {"type": event.actor}, "payload": event.payload,
        "trace_id": event.trace_id, "timestamp": event.timestamp,
    }


@app.get("/classrooms/courses")
async def catalog(student_id: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db),
                  query: str = "", offset: int = 0):
    return await browse_courses(db, query[:160].strip(), actor=student_id, offset=max(0, min(offset, 100000)))


@app.post("/classrooms", status_code=201)
async def start(
    request: StartClassroom, student_id: UUID = Depends(current_user_id),
    db: AsyncSession = Depends(get_db),
):
    document = await published_document(db, request.version_id, student_id)
    session = ClassroomSession(
        course_version_id=request.version_id, student_id=student_id, teacher_style=document["course_teacher"] or request.teacher_style,
    )
    db.add(session)
    await db.commit()
    return view(session, document)


def scene_preview(scene):
    payload = scene["payload"]
    preview = {key: scene[key] for key in ("id", "type", "title")}
    if scene["type"] == "slide":
        preview["payload"] = {key: payload[key] for key in ("elements", "canvas_background")}
    elif scene["type"] == "quiz":
        preview["summary"] = next((q["stem"] for q in payload["questions"]), "")
    elif scene["type"] == "pbl":
        preview["summary"] = payload["goal"]
    elif scene["type"] == "discussion":
        preview["summary"] = payload["topic"]
    return preview


@app.get("/classrooms/{session_id}")
async def get_session(
    session_id: UUID, student_id: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db),
    outline: bool = False,
):
    session = await own_session(db, session_id, student_id)
    document = await published_document(db, session.course_version_id, session.student_id)
    if outline:
        return [scene_preview(scene) for scene in document["scenes"]]
    return view(session, document)


async def scene_translation(db, scene, locale, student_id):
    scene_id = UUID(scene["id"])
    row = await db.get(Scene, scene_id)
    payload = await db.get(ScenePayload, scene_id)
    await db.commit()
    translated = await localized_snapshot(row, payload, locale, student_id)
    if scene["type"] == "pbl" and (scene["payload"].get("rubric") or {}).get("runtime") == "eduagent-rgb":
        translated["payload"]["rubric"]["runtime"] = "eduagent-rgb"
    return {**scene, **translated}


@app.get("/classrooms/{session_id}/scene")
async def classroom_scene(
    session_id: UUID, locale: ContentLocale, student_id: UUID = Depends(current_user_id),
    db: AsyncSession = Depends(get_db),
):
    session = await own_session(db, session_id, student_id)
    if session.status != "active":
        return None
    document = await published_document(db, session.course_version_id, session.student_id)
    scene = document["scenes"][session.scene_index]
    answered = session.state.get(scene["id"], {}).get("answered", {})
    return student_scene(await scene_translation(db, scene, locale, student_id), answered)


@app.get("/classrooms/{session_id}/events")
async def events(
    session_id: UUID, after: int = 0, last_event_id: int | None = Header(default=None),
    student_id: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db),
):
    await own_session(db, session_id, student_id)
    rows = (await db.scalars(select(ClassroomEvent).where(
        ClassroomEvent.session_id == session_id, ClassroomEvent.seq > max(after, last_event_id or 0),
    ).order_by(ClassroomEvent.seq))).all()

    async def replay():
        for row in rows:
            yield sse(row.type, envelope(row), row.seq)

    return event_stream(replay())


def related_slides(document, scene, text):
    slides = [item for item in document["scenes"] if item["type"] == "slide"]
    offsets = {int(number) - 1 for match in re.findall(r"第\s*(\d+)\s*页|(?:slide|page)\s*#?\s*(\d+)", text, re.IGNORECASE)
               for number in match if number}
    position = next(index for index, item in enumerate(document["scenes"]) if item["id"] == scene["id"])
    nearby = []
    if re.search(r"上一页|前一页|previous (?:slide|page)|last slide", text, re.IGNORECASE):
        nearby.extend(item["id"] for item in [item for item in document["scenes"][:position] if item["type"] == "slide"][-1:])
    if re.search(r"下一页|后一页|next (?:slide|page)", text, re.IGNORECASE):
        upcoming = next((item for item in document["scenes"][position + 1:] if item["type"] == "slide"), None)
        if upcoming:
            nearby.append(upcoming["id"])
    return [{**item, "slide_number": index + 1} for index, item in enumerate(slides)
            if item["id"] != scene["id"] and (index in offsets or item["id"] in nearby)]


async def prepare(db, session, document, event, localized_answer=None):
    scene = document["scenes"][session.scene_index]
    chapter = next(ch for ch in document["curriculum"]["chapters"] if ch["id"] == scene["chapter_id"])
    concept = next(
        (item for item in document["curriculum"]["concepts"] if item["id"] == scene["chapter_id"]),
        {"title": chapter["title"]},
    )
    course_id = UUID(document["course_metadata"]["course_id"])
    version_owner = UUID(document["owner_id"])
    ready_material = await db.scalar(select(Material.id).where(
        Material.course_id == course_id, readable_material(session.student_id), Material.status == "ready",
    ).limit(1))
    mastery = await read_mastery(db, session.student_id, course_id, concept)
    rollout = await db.get(Rollout, course_id)
    in_pilot = rollout is not None and session.student_id.int % 100 < rollout.percentage
    policy = rollout.profile if in_pilot and rollout.profile in {"teacher_only","history","reviewed_router"} else "adaptive"
    router_rules = {}
    if policy == "reviewed_router":
        report = await db.get(EvalRun, rollout.eval_id)
        router_rules = report.report["reviewed_router"]["rules"]
    other_slides = related_slides(document, scene, event.get("text") or "")
    await db.commit()
    progress = session.state.get(scene["id"], {})
    if scene["type"] == "pbl":
        progress = {"project_check": project_context(progress), "interaction": progress.get("interaction")}
    state = {
        "course_title":document["course_metadata"]["title"],
        "destinations":classroom_destinations(document,session.scene_index),
        "project_role": event.get("interaction",{}).get("coach") if scene["type"]=="pbl" and event["kind"]=="ask" and policy=="adaptive" else None,
        "event": event, "scene": scene,
        "other_slides": other_slides, "concept": concept, "course_id": str(course_id),
        "owner_id": str(version_owner), "has_materials": ready_material is not None,
        "mastery": mastery, "progress": {scene["id"]: progress}, "policy": policy,
        "router_rules": router_rules,
        "localized_answer": localized_answer, "student_id": str(session.student_id), "candidate": rollout.candidate if in_pilot else None,
        "version_id": str(session.course_version_id),
        "lesson_direction": teaching_direction(document["level"],document["interactive"]) if document.get("level") else "",
        "evidence": [item for item in document["evidence_manifest"]
                     if item["evidence_id"] in (scene["payload"].get("evidence_ids")
                                                or concept.get("evidence_ids", []))],
    }
    if scene["type"] == "slide" and classroom_intent(event) == "resume_point":
        locale = event.get("locale") or "zh-CN"
        state["resume_point"] = {
            "page": sum(item["type"] == "slide" for item in document["scenes"][:session.scene_index + 1]),
            "title": scene["title"],
            "locale": locale,
            "position": session.player_state.get(f"{scene['id']}:{locale}"),
        }
    return await runtime.register(db, session, state)


async def run_turn(db, session, document, run):
    trace_id = run.id
    began = monotonic()
    first_sentence_ms = None
    opening = ""
    yield sse("turn.started", {"trace_id": trace_id, "run_id": trace_id})
    try:
        queue = asyncio.Queue()
        token = live_events.set(queue)
        try:
            worker = asyncio.create_task(runtime.run_graph(classroom_pedagogy_graph, run, next_node, STEPS))
        finally:
            live_events.reset(token)
        pending = asyncio.create_task(queue.get())
        try:
            renewed = checked = monotonic()
            while not worker.done() or pending.done() or not queue.empty():
                ready, _ = await asyncio.wait({worker, pending}, timeout=1, return_when=asyncio.FIRST_COMPLETED)
                if monotonic() - checked >= 1:
                    checked = monotonic()
                    active = await db.get(AgentRun, run.id, populate_existing=True)
                    await db.commit()
                    if active.lease != run.lease or active.status in {"paused", "cancelled"}:
                        raise runtime.Halted("Run stopped")
                if monotonic()-renewed>=45 and not worker.done():
                    await runtime.renew(run)
                    renewed=monotonic()
                if pending in ready:
                    delta = pending.result()
                    if delta["type"] == "turn.delta" and first_sentence_ms is None:
                        opening += delta["payload"]["text"]
                        if any(mark in opening for mark in ".!?。！？\n"):
                            first_sentence_ms = round((monotonic() - began) * 1000)
                    yield sse(delta["type"], delta["payload"])
                    pending = asyncio.create_task(queue.get())
            graph = worker.result()
        finally:
            pending.cancel()
            worker.cancel()
            await asyncio.gather(pending, worker, return_exceptions=True)
        outcome = graph["result"]
        runtime_row = await db.get(AgentRun, run.id, with_for_update=True, populate_existing=True)
        if runtime_row.status != "running" or runtime_row.lease != run.lease:
            raise runtime.Halted("Run paused or cancelled")
        # Draft saves do not advance next_seq. Merge with the latest state under lock.
        session = await db.get(ClassroomSession, run.classroom_id, with_for_update=True, populate_existing=True)
        if session.next_seq != run.expected_seq:
            raise ValueError("Classroom has a newer turn. Reload it and retry.")
        scene_id = graph["scene"]["id"]
        if graph["event"]["kind"]=="initiative":
            actual=intervention(document,session.scene_index,session.state.get(scene_id,{}))
            if actual!=graph["event"]["signal"]:
                raise ValueError("Activity changed. The previous intervention is no longer applicable.")
        progress = session.state
        if graph["event"]["kind"] in {"answer", "interactive"}:
            current = progress.get(scene_id, {})
            if current != graph["progress"].get(scene_id, {}):
                raise ValueError("The activity changed. Reload it before submitting.")
            progress = {**progress, scene_id: {**current, **outcome["progress"][scene_id]}}
        outcome["progress"] = progress
        next_index = session.scene_index + int(outcome["advance"])
        if document.get("pending") and next_index == len(document["scenes"]):
            next_index = session.scene_index
            outcome["advance"] = False
        movement = graph["action"].get("movement")
        if movement:
            legal = classroom_destinations(document,session.scene_index)
            next_index = legal[movement]["index"]
        status = "completed" if next_index == len(document["scenes"]) else "active"
        action = graph["action"]
        sequence = compile_sequence(graph, trace_id)
        plan = sequence.model_dump(mode="json", exclude={"cues"})
        plan["steps"] = [cue.model_dump(exclude={"text"}) for cue in sequence.cues]
        from services.agent_service.app.context import update_digest
        items = [
            ("classroom.initiative", "manager", graph["event"]) if graph["event"]["kind"]=="initiative" else ("student.action", "student", graph["event"]),
            ("manager.decision", "manager", {
                **graph["decision"], "sequence": plan, "digest": update_digest(graph.get("digest",[]), graph),
                **{key: graph["agent"][key] for key in ("speaker_id", "route_reason") if key in graph["agent"]},
            }),
        ]
        pick = graph["decision"].get("director",{})
        if pick.get("focus") is not None:
            target = graph["scene"]["payload"]["elements"][pick["focus"]].get("id")
            if target:
                items.append(("classroom.effect","manager",{"scene_id":scene_id,"actionName":"spotlight","params":{"elementId":target}}))
        if "seek" in action:
            pick = {**pick,"step":action["seek"]}
        if pick.get("step") is not None:
            items.append(("classroom.effect","manager",{"scene_id":scene_id,"actionName":"seek_lab","params":{"step":pick["step"],"parameter":graph["event"]["interaction"].get("parameter")}}))
        speakers = iter([action, *action.get("peers",[])])
        drawings = {op["step"]:op for op in action["whiteboard"] if op["kind"]=="write"}
        if drawings:
            items.append(("whiteboard.action",graph["agent"]["role"],{"kind":"clear","scene_id":str(sequence.scene_id)}))
        for i, cue in enumerate(sequence.cues):
            meta = {"scene_id":str(sequence.scene_id), "speaker_id":cue.speaker,
                    "teacher_style":session.teacher_style, "cue_index":i}
            if cue.kind == "speak":
                speech = next(speakers)
                items.append(("agent.action", speech.get("role",graph["agent"]["role"]), {
                    **meta, "kind":action["kind"], "message":cue.text, "evidence":speech.get("evidence",[]),
                    "skills":action.get("skills",[]),
                    **({"persona":speech["persona"]} if "persona" in speech else {}),
                }))
            elif cue.kind == "write":
                items.append(("whiteboard.action",graph["agent"]["role"],{**meta,**drawings[cue.target]}))
        if "handoff" in action:
            items.append(("classroom.handoff", "manager", action["handoff"]))
        items.append(("turn.result", "manager", outcome))
        if outcome["advance"] or movement:
            items.append(("scene.change", "manager", {"scene_index": next_index, "status": status}))
        first = run.expected_seq
        session.scene_index, session.status, session.state = next_index, status, progress
        if outcome["correct"] is not None:
            event = graph["event"]
            prior = graph["progress"].get(graph["scene"]["id"], {})
            context = await assessment_context(db, session.id, graph["scene"],
                repeated=event["question_id"] in prior.get("answered", {}) or (event["kind"]=="interactive" and "interaction" in prior))
            delta = await observe(
                db, session=session, course=graph["course_id"], concept=graph["concept"],
                scene=graph["scene"]["id"], trace=trace_id,
                kind="quiz" if event["kind"] == "answer" else "interactive",
                score=graph["student_state"].get("grade", {}).get("score", float(outcome["correct"])), detail={
                    "question_id": event["question_id"], "answer": event["answer"],
                    "state": event["interaction"], "attempt_id": event.get("attempt_id"),
                    **context, "locale": event.get("locale"),
                },
            )
            items.append(("mastery.update", "manager", delta))
        session.next_seq = first + len(items)
        rows = [ClassroomEvent(
            session_id=session.id, seq=seq, type=kind, actor=actor, payload=payload, trace_id=trace_id,
        ) for seq, (kind, actor, payload) in enumerate(items, first)]
        db.add_all(rows)
        if graph["event"]["kind"] in ("ask","debate") and graph["event"].get("text"):
            from sqlalchemy import text as sql
            await db.execute(sql("""INSERT INTO memory_inbox(trace,actor,course,scene,topic,statement)
                VALUES (:trace,:actor,:course,:scene,:topic,:statement)"""),
                dict(trace=trace_id,actor=session.student_id,course=UUID(graph["course_id"]),
                     scene=UUID(graph["scene"]["id"]),topic=graph["concept"]["title"],statement=graph["event"]["text"]))
        runtime_row.status = "success"
        runtime_row.lease = runtime_row.lease_until = None
        await db.commit()
        await trace_recorder.success(trace_id=trace_id, output_json={
            "session_id": str(session.id), "scene_index": next_index, "correct": outcome["correct"],
            "speaker": graph["agent"]["role"] if action["message"] else None, "persona": action.get("persona"),
            "speaker_id": graph["agent"].get("speaker_id"), "route_reason": graph["agent"].get("route_reason"),
            "skills": action.get("skills", []), "teaching": plan,
            "signal": graph["decision"]["signal"],
            "director":graph["decision"].get("director"),
            "digest_items":len(graph.get("digest",[])),
            "handoff":action.get("handoff"), "delegations":action.get("log",[]), "movement":movement,
            "collaboration": ("dynamic" if action.get("live_loop") and action.get("peers") else (action.get("peer_plan") or {}).get("reason")),
            "planning": graph["resources"].get("planning"),
            "response_source": "workspace_check" if graph["resources"].get("diagnostic_hint") else None,
            "history_chars": sum(len(m["payload"].get("text", "")) for m in graph["prior_messages"]),
            "role_context": {k:len(v) for k,v in graph.get("role_notes", {}).items()
                             if any(c.speaker == k for c in sequence.cues)},
            "recall_count":len(graph["resources"].get("memory",[])),
            "adjustment":graph["resources"].get("adjustment"),
            "first_sentence_ms": first_sentence_ms if first_sentence_ms is not None else
                                 round((monotonic() - began) * 1000) if action["message"] else None,
        })
        for row in rows:
            yield sse(row.type, envelope(row), row.seq)
        yield sse("turn.completed", view(session, document))
    except runtime.Halted:
        await db.rollback()
        await runtime.release(run, "paused")
        yield sse("turn.paused", {"run_id": trace_id})
    except CancelledError:
        await db.rollback()
        await runtime.release(run, "interrupted")
        raise
    except Exception as exc:  # noqa: BLE001 - report failures on the already open SSE stream
        await db.rollback()
        await runtime.release(run, "interrupted")
        await trace_recorder.failure(trace_id=trace_id, error=exc)
        yield sse("turn.failed", {"trace_id": trace_id, "detail": str(exc)})


@app.get("/classrooms/{session_id}/sources/{evidence_id}")
async def cited_pdf(session_id: UUID, evidence_id: UUID, student_id: UUID = Depends(current_user_id),
                    db: AsyncSession = Depends(get_db)):
    session = await own_session(db, session_id, student_id)
    cited = await db.scalar(select(ClassroomEvent.seq).where(
        ClassroomEvent.session_id == session.id, ClassroomEvent.type == "agent.action",
        ClassroomEvent.payload.contains({"evidence": [{"evidence_id": str(evidence_id)}]}),
    ).limit(1))
    if cited is None:
        raise HTTPException(404, "Citation unavailable")
    asset = await db.scalar(select(Asset).join(Material, Material.asset_id == Asset.id)
        .join(EvidenceRef, EvidenceRef.material_id == Material.id)
        .join(CourseVersion, CourseVersion.course_id == Material.course_id)
        .where(CourseVersion.id == session.course_version_id, EvidenceRef.id == evidence_id, readable_material(student_id)))
    if asset is None or asset.mime_type != "application/pdf":
        raise HTTPException(404, "Original PDF unavailable")
    return Response(await object_storage.get_bytes(key=asset.storage_key), media_type="application/pdf")


@app.post("/classrooms/{session_id}/messages")
async def message(
    session_id: UUID, request: StudentAction, student_id: UUID = Depends(current_user_id),
    db: AsyncSession = Depends(get_db),
):
    session = await own_session(db, session_id, student_id)
    document = await published_document(db, session.course_version_id, session.student_id)
    if request.kind=="initiative" and session.status=="active":
        active=document["scenes"][session.scene_index]
        active_signal=intervention(document,session.scene_index,session.state.get(active["id"],{}))
        if not active_signal or not document.get("interactive"):
            raise HTTPException(409,"No eligible classroom signal")
        request.attempt_id=f"auto:{active['id']}:{active_signal['trigger']}:{active_signal.get('revision',0)}"
    if request.attempt_id:
        previous = await db.scalar(select(ClassroomEvent.seq).where(
            ClassroomEvent.session_id == session_id, ClassroomEvent.type.in_(("student.action","classroom.initiative")),
            ClassroomEvent.payload["attempt_id"].as_string() == request.attempt_id,
        ).limit(1))
        if previous is not None:
            async def completed():
                yield sse("turn.completed", view(session, document))

            return event_stream(completed())
    if session.status != "active":
        raise HTTPException(409, "Classroom completed")
    scene = document["scenes"][session.scene_index]
    if request.scene_id is not None and str(request.scene_id) != scene["id"]:
        raise HTTPException(409, "The current slide has changed. Open it and ask again.")
    if request.kind == "ask" and not request.text.strip():
        raise HTTPException(422, "Enter a question")
    if request.kind == "debate" and scene["type"] not in {"slide", "discussion"}:
        raise HTTPException(422, "Open a discussion scene to start a debate")
    localized_answer = None
    if request.kind == "answer":
        questions = scene["payload"].get("questions", []) if scene["type"] == "quiz" else []
        question = next((q for q in questions if q["id"] == request.question_id), None)
        if question is None or question["answer"] is None or (request.answer is None and not request.choice_indices):
            raise HTTPException(422, "Select a gradable question and submit an answer")
        if request.choice_indices and any(index < 0 or index >= len(question["options"]) for index in request.choice_indices):
            raise HTTPException(422, "Select a valid answer option")
        if request.locale and not question["options"]:
            translated = await scene_translation(db, scene, request.locale, student_id)
            localized_answer = next(q["answer"] for q in translated["payload"]["questions"]
                                    if q["id"] == request.question_id)
    if request.kind == "interactive" and scene["type"] != "interactive":
        raise HTTPException(422, "This scene does not accept interactive progress")
    event = request.model_dump(mode="json")
    if request.kind=="initiative":
        event.update(text=active_signal["topic"], interaction={}, signal=active_signal, prefer_board=False)
    contract = scene["payload"].get("state_contract",{})
    if contract.get("activity")=="trace_lab" and request.kind in {"ask","interactive"}:
        step=request.interaction.get("step",session.state.get(scene["id"],{}).get("interaction",{}).get("step",0))
        if type(step) is not int or not 0<=step<=len(contract["frames"]):
            raise HTTPException(422,"Invalid experiment step")
        if request.kind=="interactive" and (step==len(contract["frames"]) or type(request.interaction.get("prediction")) not in (int,float)):
            raise HTTPException(422,"Predict a number before the final step")
        from services.generation_service.app.experiments import select_frames
        curve = contract.get("curve")
        parameter=request.interaction.get("parameter",(curve or {}).get("initial",1))
        if type(parameter) is not int or not 1<=parameter<=8:
            raise HTTPException(422,"Parameter outside the allowed range")
        frames = select_frames(contract,parameter)
        prev=frames[step-1] if step else {}
        current=frames[min(step,len(frames)-1)]
        event["interaction"]={"mode":contract["mode"],"step":step,"values":prev.get("values",contract["values"]),
                              "previous":prev.get("value"),"index":current["i"],"left":current.get("left"),
                              "right":current.get("right"),"prediction":request.interaction.get("prediction")}
        if curve:
            event["interaction"].update(parameter=parameter, formula=curve["formula"], intercept=curve["b"],
                                        units=[curve["x"],curve["parameter"],curve["y"]])
        if contract["mode"]=="binary":
            event["interaction"]["target"]=contract["values"][-2]
    event.update(scene_id=scene["id"], teacher_style=session.teacher_style)
    run = await prepare(db, session, document, event, localized_answer)
    return event_stream(run_turn(db, session, document, await runtime.claim(run.id)))


class Direction(BaseModel):
    action: Literal["pause", "cancel", "steer"]
    instruction: str = Field(default="", max_length=2000)


def run_info(run):
    return {"id": run.id, "status": run.status, "node": run.last_node, "usage": run.usage, "limits": run.limits}


@app.get("/classrooms/{session_id}/runs")
async def get_runs(session_id: UUID, student_id: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    session = await own_session(db, session_id, student_id)
    runs = (await db.scalars(select(AgentRun).where(AgentRun.classroom_id == session_id)
                             .order_by(AgentRun.created_at.desc()).limit(15))).all()
    now = datetime.now(UTC)
    return [{**run_info(run), "resumable": run.expected_seq == session.next_seq
             and run.status in runtime.RESUMABLE and (run.lease_until is None or run.lease_until <= now)}
            for run in runs]


async def classroom_run(db, session_id, run_id, student_id, lock=False):
    row = await db.get(AgentRun, run_id, with_for_update=lock)
    if row is None or row.classroom_id != session_id or row.owner_id != student_id:
        raise HTTPException(404, "Run not found")
    return row


@app.post("/classrooms/{session_id}/runs/{run_id}/control")
async def direction(session_id: UUID, run_id: UUID, request: Direction,
                    student_id: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    run = await classroom_run(db, session_id, run_id, student_id, lock=True)
    if run.status in ("success", "cancelled"):
        raise HTTPException(409, "Run is closed")
    if request.action == "steer":
        run.steering = request.instruction
    else:
        run.status = "paused" if request.action == "pause" else "cancelled"
    await db.commit()
    return run_info(run)


@app.post("/classrooms/{session_id}/runs/{run_id}/resume")
async def resume(session_id: UUID, run_id: UUID, student_id: UUID = Depends(current_user_id),
                 db: AsyncSession = Depends(get_db)):
    run = await classroom_run(db, session_id, run_id, student_id)
    session = await own_session(db, session_id, student_id)
    if session.next_seq != run.expected_seq:
        raise HTTPException(409, "This run belongs to an earlier classroom turn")
    doc = await published_document(db, session.course_version_id, session.student_id)
    if run.state.get("event",{}).get("kind")=="initiative":
        current=intervention(doc,session.scene_index,session.state.get(run.state["scene"]["id"],{}))
        if current!=run.state["event"]["signal"]:
            raise HTTPException(409,"The learning activity changed since the interruption")
    # Access may have been withdrawn while the run was paused. A saved prompt can contain
    # excerpts fetched through MCP beyond the evidence bound to the visible slide.
    sources = run.state.get("resources", {}).get("evidence", run.state.get("evidence", []))
    ids = {UUID(item["evidence_id"]) for item in sources if item.get("material_id")}
    if ids:
        accessible = await db.scalars(select(EvidenceRef.id).join(Material, Material.id == EvidenceRef.material_id)
            .where(EvidenceRef.id.in_(ids), Material.course_id == UUID(run.state["course_id"]),
                   readable_material(student_id)))
        if ids != set(accessible):
            raise HTTPException(409, "Source access changed. Ask the question again.")
    await db.commit()
    return event_stream(run_turn(db, session, doc, await runtime.claim(run_id)))


@app.get("/classrooms/{session_id}/mastery")
async def mastery(session_id: UUID, student_id: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    session = await own_session(db, session_id, student_id)
    version = await db.get(CourseVersion, session.course_version_id)
    rows = (await db.scalars(select(StudentConceptMastery).where(
        StudentConceptMastery.student_id == student_id, StudentConceptMastery.course_id == version.course_id,
    ).order_by(StudentConceptMastery.title))).all()
    return [{"concept": row.title, **row.snapshot} for row in rows]


from services.agent_service.app.playback import router as playback_router
from services.harness_runtime.app.admin import router as admin_router
from services.harness_runtime.app.evaluation import router as evaluation_router
from services.learner_service.app.projects import router as project_router

app.include_router(playback_router)
app.include_router(admin_router)
app.include_router(evaluation_router)
from services.learner_service.app.quiz import router as quiz_router
from services.learner_service.app.study import router as study_router
from services.learner_service.app.workspace import router as workspace_router

app.include_router(study_router)

app.include_router(project_router)
app.include_router(quiz_router)
app.include_router(workspace_router)
