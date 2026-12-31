from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import String, cast, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from services.agent_service.app.models import ClassroomSession
from services.course_service.app.api.routes.content import current_user_id
from services.course_service.app.db.session import get_db
from services.course_service.app.models.course import Course
from services.course_service.app.models.trace import Trace, TraceEvent
from services.course_service.app.tracing.recorder import trace_recorder
from services.harness_runtime.app.models import AgentRun, ToolApproval
from services.harness_runtime.app.providers import providers, settings
from services.harness_runtime.app.tools import TOOLS, call_tool, discover

router = APIRouter()


async def owning(db, course_id, owner):
    course = await db.scalar(select(Course).where(Course.id == course_id, Course.owner_id == owner))
    if course is None:
        raise HTTPException(404, "Course not found")
    return course


class ToolRequest(BaseModel):
    name: str
    arguments: dict = Field(default_factory=dict)


@router.get("/courses/{course_id}/tools")
async def tools(course_id: UUID, owner: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    await owning(db, course_id, owner)
    remote = await discover()
    return [{
        "name": tool.name, "description": tool.description,
        "schema": tool.input_schema.model_json_schema(), "approval": tool.approval,
        "available": not tool.remote or tool.remote in remote and (
            not tool.approval or bool(settings.github_mcp_token.get_secret_value())
        ),
    } for tool in TOOLS.values() if "teacher" in tool.roles and (not tool.name.startswith("github.") or owner == settings.ops_admin_id)]


@router.post("/courses/{course_id}/tools")
async def invoke(course_id: UUID, request: ToolRequest, owner: UUID = Depends(current_user_id),
                 db: AsyncSession = Depends(get_db)):
    await owning(db, course_id, owner)
    tool = TOOLS.get(request.name)
    if tool is None or "teacher" not in tool.roles or (tool.name.startswith("github.") and owner != settings.ops_admin_id):
        raise HTTPException(403, "Tool is unavailable to teachers")
    try:
        arguments = tool.input_schema.model_validate(request.arguments).model_dump(mode="json")
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_input=False, include_context=False)) from exc
    trace = await trace_recorder.start(
        trace_type="workbench", source_service="harness-runtime", operation="workbench.tool",
        actor_type="teacher", actor_id=owner, course_id=course_id, input_json={"tool": tool.name, "arguments": arguments},
    )
    if tool.approval:
        approval = ToolApproval(owner_id=owner, course_id=course_id, tool=tool.name,
                                trace_id=trace, arguments=arguments)
        db.add(approval)
        await db.commit()
        await trace_recorder.event(trace_id=trace, seq=1, event_type="approval.requested",
                                   payload_json={"approval_id": str(approval.id), "tool": tool.name})
        return {"status": "pending", "approval_id": approval.id, "trace_id": trace}
    try:
        result = await call_tool(tool.name, arguments, role="teacher", course_id=course_id,
                                 owner_id=owner, trace_id=trace, actor=owner)
        await trace_recorder.success(trace_id=trace, output_json={"result": result})
        return {"status": "success", "result": result, "trace_id": trace}
    except Exception as exc:
        await trace_recorder.failure(trace_id=trace, error=exc)
        raise HTTPException(502, str(exc)) from exc


class Approval(BaseModel):
    approve: bool


@router.post("/courses/{course_id}/tool-approvals/{approval_id}")
async def approve(course_id: UUID, approval_id: UUID, choice: Approval, owner: UUID = Depends(current_user_id),
                  db: AsyncSession = Depends(get_db)):
    row = await db.get(ToolApproval, approval_id, with_for_update=True)
    if row is None or row.course_id != course_id or row.owner_id != owner:
        raise HTTPException(404, "Tool approval not found")
    if row.tool.startswith("github.") and owner != settings.ops_admin_id:
        raise HTTPException(403, "Tool is unavailable")
    if row.status != "pending":
        raise HTTPException(409, "Approval already decided")
    row.status = "executing" if choice.approve else "rejected"
    await db.commit()
    await trace_recorder.event(trace_id=row.trace_id, seq=2,
                               event_type="approval.granted" if choice.approve else "approval.rejected",
                               payload_json={"approval_id": str(row.id), "teacher_id": str(owner)})
    try:
        if choice.approve:
            row.result = await call_tool(row.tool, row.arguments, role="teacher", course_id=course_id,
                                         owner_id=owner, approved=True, trace_id=row.trace_id, actor=owner)
            row.status = "success"
        await db.commit()
        await trace_recorder.success(trace_id=row.trace_id, output_json={"status": row.status, "result": row.result})
        return {"status": row.status, "result": row.result, "trace_id": row.trace_id}
    except Exception as exc:
        row.status = "failed"
        await db.commit()
        await trace_recorder.failure(trace_id=row.trace_id, error=exc)
        raise HTTPException(502, str(exc)) from exc


@router.get("/ops/overview")
async def overview(owner: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    if owner != settings.ops_admin_id:
        raise HTTPException(403, "Operations access requires the admin identity")
    outcome = (await db.execute(select(Trace.trace_type, Trace.status, func.count(Trace.id),
        func.percentile_cont(0.95).within_group(Trace.latency_ms)).group_by(Trace.trace_type, Trace.status))).all()
    usage = (await db.execute(select(
        Trace.output_json["provider"].astext.label("provider"),
        Trace.output_json["model"].astext.label("model"), func.count(Trace.id),
        func.coalesce(func.sum(Trace.output_json["tokens"].as_integer()), 0),
        func.coalesce(func.sum(Trace.output_json["cost"].as_float()), 0.0),
        func.percentile_cont(0.95).within_group(Trace.latency_ms),
    ).where(Trace.trace_type == "provider", Trace.status == "success")
      .group_by("provider", "model"))).all()
    active = (await db.execute(select(AgentRun.status, func.count(AgentRun.id)).group_by(AgentRun.status))).all()
    return {
        "providers": [{"name": p.name, "model": p.model, "priced": bool(p.input_per_million or p.output_per_million)}
                      for p in providers()],
        "daily_requests_per_actor": settings.provider_daily_calls,
        "traces": [{"kind": k, "status": s, "count": n, "p95_ms": p95} for k, s, n, p95 in outcome],
        "provider_usage": [
            {"provider": name, "model": model, "calls": count, "tokens": tokens, "estimated_cost": cost, "p95_ms": p95}
            for name, model, count, tokens, cost, p95 in usage
        ],
        "runs": [{"status": status, "count": n} for status, n in active],
    }


def trace_access(actor):
    consent = select(ClassroomSession.id).where(
        cast(ClassroomSession.id, String) == Trace.input_json["session_id"].astext,
        ClassroomSession.player_state.contains({"training_consent": True}),
    ).exists()
    return or_(Trace.actor_id == actor, (Trace.operation == "classroom.turn") & consent)


@router.get("/courses/{course_id}/traces")
async def traces(course_id: UUID, owner: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    await owning(db, course_id, owner)
    rows = (await db.scalars(select(Trace).where(Trace.course_id == course_id, trace_access(owner))
                             .order_by(desc(Trace.started_at)).limit(70))).all()
    return [{"id": row.id, "operation": row.operation, "kind": row.trace_type, "status": row.status,
             "latency_ms": row.latency_ms, "started_at": row.started_at} for row in rows]


def trace_view(value):
    """Keep historical traces readable without exposing the learner profile."""
    if isinstance(value, list):
        return [trace_view(item) for item in value]
    if not isinstance(value, dict):
        return value
    hidden = {"memory", "memories", "learner_memory", "learning_history", "role_notes", "own_notes", "recall", "learning_notes", "model_input", "prior_progress", "progress", "prompt", "raw", "recent_errors"}
    if value.get("tool") == "learning.history":
        hidden.add("result")
    return {key: trace_view(item) for key, item in value.items() if key not in hidden}


@router.get("/courses/{course_id}/traces/{trace_id}")
async def trace_detail(course_id: UUID, trace_id: UUID, owner: UUID = Depends(current_user_id),
                       db: AsyncSession = Depends(get_db)):
    await owning(db, course_id, owner)
    trace = await db.scalar(select(Trace).where(Trace.id == trace_id, Trace.course_id == course_id, trace_access(owner)))
    if trace is None:
        raise HTTPException(404, "Course trace not found")
    events = (await db.scalars(select(TraceEvent).where(TraceEvent.trace_id == trace_id)
                              .order_by(TraceEvent.seq))).all()
    children = (await db.scalars(select(Trace).where(Trace.parent_trace_id == trace_id)
                                .order_by(Trace.started_at))).all()
    return trace_view({
        "id": trace.id, "status": trace.status, "input": trace.input_json, "output": trace.output_json,
        "events": [{"node": evt.node, "type": evt.event_type, "data": evt.payload_json} for evt in events],
        "spans": [{"id": c.id, "operation": c.operation, "status": c.status, "input": c.input_json,
                   "output": c.output_json, "error": c.error_json, "latency_ms": c.latency_ms} for c in children],
    })
