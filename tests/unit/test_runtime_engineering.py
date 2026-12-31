import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from services.agent_service.app import planner
from services.agent_service.app.classroom import peer_plan
from services.agent_service.app.context import HISTORY_CHARS, compress_history, project_context
from services.agent_service.app.graph import after_lead, collect_evidence, decide, route
from services.generation_service.app import worker
from services.harness_runtime.app import providers
from services.harness_runtime.app.admin import trace_view
from services.harness_runtime.app.runtime import trace_payload
from services.harness_runtime.app.tools import call_tool


def slide(question="为何是 NaN"):
    return {"scene": {"type": "slide"}, "event": {"kind": "ask", "text": question},
            "concept": {"title": "Accumulator"}, "student_id": str(uuid4()), "course_id": str(uuid4()),
            "evidence": [], "has_materials": False,
            "mastery": {"mastery": .25, "attempts": 2, "recent_errors": [{"item": "q"}]}}


@pytest.mark.parametrize("question,expected", [
    ("给个提示", None), ("请助教解释一下", None), ("TA, help me", None),
    ("为何是 NaN", "analysis"), ("Where did we stop?", None),
])
def test_speaker_handoff(question, expected):
    state = slide(question)
    state.update(decide(state))
    state.update(route(state))
    plan = peer_plan(state, state["agent"]["speaker_id"])
    assert (plan or {}).get("speaker") == expected
    assert after_lead({"action": {"peer_plan": plan}}) == ("peer_response" if expected else "outcome_analyzer")
    assert after_lead({"action": {"peer_plan": plan, "peers": [{}]}}) == "outcome_analyzer"


def test_old_anchor_and_recent_tail_survive_without_duplicate_turns():
    rows = [SimpleNamespace(actor="student", payload={"text": str(i) + "a"*500 + "suffix"}) for i in range(22)]
    rows.append(SimpleNamespace(actor="student", payload={"text": "数组 NaN"}))
    result = compress_history([rows[0], *rows], "数组 NaN")
    strings = [r["payload"]["text"] for r in result]
    assert strings[0] == "数组 NaN" and strings[-1].endswith("suffix")
    assert sum(map(len, strings)) <= HISTORY_CHARS and len(strings) == len(set(strings))


def test_saved_project_shows_stale_test_and_only_first_failure():
    failure = {"passed": False, "actual": 1, "expected": 2, "stdout": "private"}
    progress = {"workspace": {"entry": "solve.mjs", "revision": 3,
                "files": {"solve.mjs": "entry", "other": "private"},
                "runs": [{"action": "command"}, {"revision": 2, "stage": "first", "action": "test",
                          "passed": False, "checks": [failure, {"passed": False, "actual": "private"}]}]}}
    context = project_context(progress)
    assert context["needs_rerun"] and context["failure"]["expected"] == "2"
    assert "private" not in json.dumps(context)


@pytest.mark.parametrize("call", [
    {"name": "github__create_issue", "arguments": "{}"},
    {"name": "learning__history", "arguments": "{"},
    {"name": "learning__history", "arguments": '{"query":"x","owner_id":"other"}'},
    {"name": "knowledge__get_source", "arguments": '{"evidence_id":"unknown"}'},
])
async def test_invalid_plan_stops_without_calling_tools(monkeypatch, call):
    model, read = AsyncMock(return_value=[call]), AsyncMock()
    monkeypatch.setattr(planner, "complete", model)
    monkeypatch.setattr(planner, "call_tool", read)
    state = {**slide(), "has_materials": True, "evidence": [{"evidence_id": "ok", "text": "page"}]}
    result = await planner.plan(state, {})
    assert model.await_count == 1 and not read.await_count
    assert result["planning"]["stop"] == "no_progress"


async def test_no_model_call_after_tool_budget(monkeypatch):
    model = AsyncMock()
    monkeypatch.setattr(planner, "complete", model)
    token = providers.current_budget.set({"tools": 5, "tool_limit": 5})
    try:
        assert (await planner.plan(slide(), {}))["planning"]["stop"] == "tool_limit"
        assert not model.await_count
    finally:
        providers.current_budget.reset(token)


async def test_source_question_never_uses_personal_history(monkeypatch):
    tool = AsyncMock(return_value={})
    monkeypatch.setattr("services.agent_service.app.graph.call_tool", tool)
    state = slide("结合之前的内容，请给我出处")
    state.update(decide(state))
    await collect_evidence(state)
    assert [c.args[0] for c in tool.await_args_list] == ["scene.current"]


async def test_external_write_requires_role_and_approval():
    for role, approved in (("student", True), ("teacher", False)):
        with pytest.raises(PermissionError):
            await call_tool("github.create_issue", {}, role=role, approved=approved)


def test_trace_redacts_old_and_new_memory_forms():
    event = trace_payload("resources", {"resources": {"memory": [{"note": "private"}]}})
    assert event == {"recall_count": 1}
    assert trace_view({"model_input": {"history": ["private"]}, "progress": {"files": "private"}}) == {}


def test_late_chapter_failure_cannot_overwrite_new_cursor():
    job = SimpleNamespace(epoch=3, done=1, status="draft", outline={"title": "Course"})
    assert worker.current_step(job, 3, 1, True)
    for cursor in [(3, 0, True), (2, 1, True), (3, 1, False)]:
        assert not worker.current_step(job, *cursor)
    job.status = "completed"
    assert not worker.current_step(job, 3, 1, True)


async def test_resume_uses_validated_chapter_without_replanning(monkeypatch):
    document = {"evidence_manifest": [], "scenes": [{"id": "stable"}]}
    job = SimpleNamespace(spec={"validated_chapter": {"index": 1, "attempt": 2, "document": document}})
    notes = AsyncMock(return_value={"document": document})
    monkeypatch.setattr(worker, "narrate", notes)
    monkeypatch.setattr(worker.trace_recorder, "event", AsyncMock())
    output = await worker.generate_step({"phase": "draft", "trace_id": uuid4()}, job, 4, 1)
    assert output["document"] == document and notes.await_count == 1
    assert notes.call_args.args[0]["attempt"] == 2


async def test_empty_provider_response_uses_configured_backup(monkeypatch):
    models = [providers.Provider(name=n, model=n, base_url="https://test") for n in ("primary", "backup")]
    monkeypatch.setattr(providers, "providers", lambda task: models)
    request = httpx.Request("POST", "https://test")
    calls = AsyncMock(side_effect=[
        httpx.Response(200, content=b"null", request=request),
        httpx.Response(200, json={"choices": [{"message": {"content": "answer"}}]}, request=request),
    ])
    monkeypatch.setattr(httpx.AsyncClient, "post", calls)
    assert await providers.complete("prompt", {}) == "answer" and calls.await_count == 2


async def test_project_hint_uses_saved_run_without_giving_code(monkeypatch):
    from services.agent_service.app.graph import collect_tools, execute

    read = AsyncMock(return_value={})
    monkeypatch.setattr("services.agent_service.app.graph.call_tool", read)
    state = slide("请助教只给一步提示")
    state["scene"] = {"id": "p", "type": "pbl"}
    check = {"input": "[1,2,3]", "actual": "3", "expected": "6"}
    project = {"revision": 1, "tested_revision": 1, "failure": check, "needs_rerun": False}
    state["progress"] = {"p": {"project_check": project}}
    state.update(decide(state))
    state.update(route(state))
    state.update(await collect_tools(state))
    message = (await execute(state))["action"]["message"]
    assert "返回 3" in message and "期望是 6" in message and "return" not in message
    project.update(revision=2, needs_rerun=True)
    state.update(await collect_tools(state))
    assert "重新运行" in (await execute(state))["action"]["message"]


async def test_no_retry_after_partial_stream(monkeypatch):
    models = [providers.Provider(name=n, model=n, base_url="https://test") for n in ("primary", "backup")]
    monkeypatch.setattr(providers, "providers", lambda task: models)
    calls = []

    class Stream:
        async def __aenter__(self):
            calls.append(True)
            return self

        async def __aexit__(self, *exc):
            pass

        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"first"}}]}'
            raise httpx.ReadTimeout("interruption")

    monkeypatch.setattr(httpx.AsyncClient, "stream", lambda *args, **kwargs: Stream())
    with pytest.raises(httpx.ReadTimeout):
        await providers.complete("prompt", {}, on_delta=AsyncMock())
    assert len(calls) == 1


async def test_revoked_excerpt_prevents_resume(monkeypatch):
    from fastapi import HTTPException
    from services.agent_service.app import main

    actor, course, classroom, version, run_id = [uuid4() for _ in range(5)]
    session = SimpleNamespace(next_seq=8, student_id=actor, course_version_id=version)
    saved = {"material_id": str(uuid4()), "evidence_id": str(uuid4())}
    run = SimpleNamespace(expected_seq=8, state={"course_id": str(course), "resources": {"evidence": [saved]}})
    db = AsyncMock()
    db.scalars.return_value = []
    monkeypatch.setattr(main, "classroom_run", AsyncMock(return_value=run))
    monkeypatch.setattr(main, "own_session", AsyncMock(return_value=session))
    monkeypatch.setattr(main, "published_document", AsyncMock(return_value={}))
    claim = AsyncMock()
    monkeypatch.setattr(main.runtime, "claim", claim)
    with pytest.raises(HTTPException) as denied:
        await main.resume(classroom, run_id, actor, db)
    assert denied.value.status_code == 409 and claim.await_count == 0


def test_policy_contracts_and_history_regression():
    from eval.orchestration.engineering import PROBE, ROUTES, history_comparison, routing

    for cases in (ROUTES, PROBE):
        report = routing(cases)
        assert not report["adaptive"]["misses"]
        assert report["teacher_only"]["hits"] < report["history"]["hits"] < report["adaptive"]["hits"]
    for case in history_comparison():
        assert case["bounded"]["chars"] <= HISTORY_CHARS and case["bounded"]["anchor"]
