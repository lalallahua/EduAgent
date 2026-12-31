import asyncio
from datetime import UTC, datetime, timedelta
from time import perf_counter
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, or_, select, text, update

from services.agent_service.app.context import compress_history, history_budget
from services.agent_service.app.models import ClassroomEvent
from services.course_service.app.db.session import AsyncSessionLocal
from services.course_service.app.models.trace import Trace, TraceEvent
from services.course_service.app.tracing.recorder import sanitize, trace_recorder
from services.harness_runtime.app.models import AgentCheckpoint, AgentRun
from services.harness_runtime.app.providers import (
    current_actor,
    current_budget,
    current_candidate,
    current_trace,
    settings,
    transient,
)
from services.harness_runtime.app.telemetry import tracer


class Halted(Exception):
    pass


LIMITS = {"steps": 18, "tools": 5, "seconds": 220, "retries": 1}


async def register(db, session, state):
    trace_id = await trace_recorder.start(
        trace_type="classroom", source_service="harness-runtime", operation="classroom.turn",
        actor_type="student", actor_id=session.student_id, course_id=UUID(state["course_id"]),
        course_version_id=session.course_version_id, scene_id=UUID(state["scene"]["id"]),
        input_json={"session_id": str(session.id), "event": state["event"], "mastery": state["mastery"]},
    )
    run = AgentRun(
        id=trace_id, classroom_id=session.id, owner_id=session.student_id, state=state,
        limits={**LIMITS, "tokens": settings.classroom_model_tokens},
        usage={}, status="pending", expected_seq=session.next_seq,
    )
    db.add(run)
    await db.commit()
    return run


RESUMABLE = ("pending", "paused", "interrupted", "running")


async def interrupt_expired():
    """Reconcile runs left behind by a stopped worker without touching a live lease."""
    async with AsyncSessionLocal.begin() as db:
        expired = update(AgentRun).where(
            AgentRun.status == "running", AgentRun.lease_until <= func.now(),
        ).values(status="interrupted", lease=None, lease_until=None).returning(AgentRun.id).cte()
        await db.execute(update(Trace).where(Trace.id.in_(select(expired.c.id)))
                         .values(status="interrupted").execution_options(synchronize_session=False))


async def claim(run_id):
    now = datetime.now(UTC)
    lease = uuid4()
    async with AsyncSessionLocal.begin() as db:
        changed = await db.scalar(update(AgentRun).where(
            AgentRun.id == run_id,
            AgentRun.status.in_(RESUMABLE),
            or_(AgentRun.lease_until.is_(None), AgentRun.lease_until <= now),
        ).values(status="running", lease=lease, lease_until=now + timedelta(seconds=150))
          .returning(AgentRun))
        if changed is None:
            raise HTTPException(409, "Run is already active or closed")
        trace = await db.get(Trace, run_id)
        trace.status = "running"
    return changed


async def renew(run):
    """Do not allow a slow, still connected tool call to lose its lease."""
    async with AsyncSessionLocal.begin() as db:
        renewed = await db.scalar(update(AgentRun).where(
            AgentRun.id==run.id, AgentRun.lease==run.lease, AgentRun.status=="running",
        ).values(lease_until=datetime.now(UTC)+timedelta(seconds=150)).returning(AgentRun.id))
        if renewed is None:
            raise Halted("Run stopped")


async def control(run, state, lane):
    async with AsyncSessionLocal.begin() as db:
        current = await db.get(AgentRun, run.id, with_for_update=True)
        if current.lease != run.lease or current.status in ("paused", "cancelled"):
            raise Halted(current.status)
        if current.steering and lane != "outcome_analyzer":
            state["steering"] = current.steering
        current.lease_until = datetime.now(UTC) + timedelta(seconds=150)


def usage_snapshot(budget):
    return {key: budget[key] for key in ("steps", "tools", "tokens", "seconds", "retries")}


def trace_payload(field, changes):
    payload = changes[field]
    if field == "resources":
        payload = {k: v for k, v in payload.items() if k not in {"memory", "related"}}
        payload["recall_count"] = len(changes[field].get("memory", []))
    if field == "result":
        payload = {k: v for k, v in payload.items() if k != "progress"}
    return sanitize(payload)


async def checkpoint(run, state, node, changes, budget, event_map):
    started = perf_counter()
    async with AsyncSessionLocal.begin() as db:
        row = await db.get(AgentRun, run.id, with_for_update=True)
        if row.lease != run.lease or row.status!="running":
            raise Halted(row.status)
        seq = budget["steps"]
        saved = {key: value for key, value in state.items() if key not in {"prior_messages", "role_notes", "resume_node"}}
        # Store the tool output once. Keep source identifiers for the authorization check on resume.
        collected = saved.get("resources")
        if collected and (node == "collect_tools" or row.state.get("resource_seq")):
            saved["resource_seq"] = seq if node == "collect_tools" else row.state["resource_seq"]
            compact = {**saved, "resources":{"evidence":[
                {k:e[k] for k in ("material_id","evidence_id") if k in e}
                for e in collected.get("evidence",[])]}}
        else:
            compact = saved
        row.state, row.last_node = compact, node
        row.usage = usage_snapshot(budget)
        db.add(AgentCheckpoint(run_id=run.id, seq=seq, node=node, state=saved if node=="collect_tools" else compact))
        db.add(TraceEvent(
            trace_id=run.id, seq=seq, node=node,
            event_type=event_map[node], payload_json={
                **trace_payload(event_map[node].removeprefix("classroom."), changes), "_checkpoint_db_ms": round((perf_counter() - started) * 1000, 2),
            },
        ))


async def read_history(db, run):
    history = (await db.scalars(select(ClassroomEvent).where(
        ClassroomEvent.session_id == run.classroom_id, ClassroomEvent.seq < run.expected_seq,
        ClassroomEvent.type.in_(("student.action", "agent.action")),
        ClassroomEvent.timestamp >= func.now() - text("interval '1 year'"),
    ).order_by(ClassroomEvent.seq.desc()).limit(24))).all()
    return compress_history(history, run.state["event"].get("text", ""), history_budget(run.state))


async def run_graph(graph, run, route_after, event_map):
    state = dict(run.state)
    async with AsyncSessionLocal() as db:
        if ref := state.get("resource_seq"):
            original = await db.get(AgentCheckpoint,(run.id,ref))
            state["resources"] = original.state["resources"]
        if state.get("policy")!="teacher_only":
            state["digest"] = await db.scalar(select(ClassroomEvent.payload["digest"]).where(
                ClassroomEvent.session_id==run.classroom_id,ClassroomEvent.type=="manager.decision",
                ClassroomEvent.seq<run.expected_seq,
                ClassroomEvent.timestamp>=func.now()-text("interval '1 year'"),
            ).order_by(ClassroomEvent.seq.desc()).limit(1)) or []
        state["prior_messages"] = [] if state.get("policy") == "teacher_only" else await read_history(db, run)
        notes = {}
        if state.get("policy") not in {"teacher_only", "history"}:
            # Select per speaker, across this learner's sessions of the same chapter.
            rows = await db.execute(text("""
                WITH prior AS (
                  SELECT coalesce(e.payload->>'speaker_id', CASE e.actor WHEN 'ta' THEN 'assistant'
                      WHEN 'classmate' THEN 'analysis' ELSE 'teacher' END) AS speaker,
                      left(e.payload->>'message',220) AS body, e.timestamp, e.seq
                  FROM classroom_events e JOIN classroom_sessions c ON e.session_id=c.id
                  JOIN traces t ON t.id=e.trace_id JOIN scenes s ON s.id=t.scene_id
                  WHERE c.student_id=:actor AND c.course_version_id=:version AND s.chapter_id=:chapter
                    AND e.type='agent.action' AND e.timestamp>now()-interval '30 days'
                    AND (e.session_id<>:session OR e.seq<:seq)
                ), ranked AS (
                  SELECT *,row_number() OVER(PARTITION BY speaker ORDER BY timestamp DESC,seq DESC) AS rank FROM prior
                ) SELECT speaker,body FROM ranked WHERE rank<=2 ORDER BY rank DESC
            """),dict(actor=run.owner_id,version=UUID(state["version_id"]),chapter=UUID(state["scene"]["chapter_id"]),
                      session=run.classroom_id,seq=run.expected_seq))
            for speaker, body in rows:
                notes.setdefault(speaker, []).append(body)
        state["role_notes"] = notes
    budget = {"steps": 0, "tools": 0, "tokens": 0, "seconds": 0, "retries": 0, **run.usage}
    budget.update(token_limit=run.limits["tokens"], tool_limit=run.limits["tools"])
    context = [
        (current_candidate, current_candidate.set(state.get("candidate"))),
        (current_trace, current_trace.set(run.id)),
        (current_actor, current_actor.set(run.owner_id)),
        (current_budget, current_budget.set(budget)),
    ]
    try:
        lane = route_after(run.last_node, state)
        await control(run, state, lane)
        if lane == "__end__":
            return state
        state["resume_node"] = lane
        while True:
            start = perf_counter()
            try:
                room = run.limits["seconds"] - budget["seconds"]
                if room <= 0 or budget["steps"] >= run.limits["steps"]:
                    raise ValueError("Run budget reached")
                with tracer.start_as_current_span("harness.graph", attributes={"eduagent.run_id": str(run.id)}):
                    async with asyncio.timeout(room):
                        async for update_fields in graph.astream(state, stream_mode="updates"):
                            for node, changes in update_fields.items():
                                budget["steps"] += 1
                                if budget["steps"] > run.limits["steps"]:
                                    raise ValueError("Run step budget reached")
                                elapsed = perf_counter()
                                budget["seconds"] += elapsed - start
                                start = elapsed
                                state.update(changes)
                                try:
                                    await checkpoint(run, state, node, changes, budget, event_map)
                                except BaseException:
                                    budget["steps"] -= 1
                                    raise
                                budget.pop("streamed", None)
                                lane = route_after(node, state)
                                await control(run, state, lane)
                                if lane != "__end__" and state.get("steering") != state.get("applied_steering"):
                                    # Re-enter at the next node with the newest teacher/student direction.
                                    state["applied_steering"] = state.get("steering")
                                    break
                            else:
                                continue
                            break
                        else:
                            return state
                state["resume_node"] = lane
            except (Exception, asyncio.CancelledError) as exc:
                budget["seconds"] += perf_counter() - start
                if (budget["retries"] >= run.limits["retries"] or not transient(exc)
                        or budget.get("streamed")):
                    raise
                budget["retries"] += 1
                with tracer.start_as_current_span("harness.retry"):
                    await asyncio.sleep(0.35)
                    budget["seconds"] += 0.35
                state["resume_node"] = lane
    finally:
        run.usage = usage_snapshot(budget)
        for variable, token in reversed(context):
            variable.reset(token)



async def release(run, status):
    async with AsyncSessionLocal.begin() as db:
        row = await db.get(AgentRun, run.id, with_for_update=True)
        if row.lease == run.lease:
            row.usage = run.usage
            if row.status == "running":
                row.status = status
            row.lease = row.lease_until = None
            trace = await db.get(Trace, run.id)
            trace.status = row.status
