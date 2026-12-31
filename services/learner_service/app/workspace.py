from services.harness_runtime.app.sandbox import Configuration, execute
import json
from pathlib import PurePosixPath
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from services.learner_service.app.milestones import progress, RGB_STAGES
from services.course_service.app.api.routes.content import current_user_id
from services.course_service.app.db.session import get_db
from services.course_service.app.tracing.recorder import trace_recorder
from services.learner_service.app.learning import observe
from services.learner_service.app.projects import project

router = APIRouter()
PATH = "/classrooms/{session_id}/projects/{scene_id}/workspace"
RGB = {
    "entry": "adjust.mjs",
    "files": {
        "adjust.mjs": "export default function adjust([red, green, blue]) {\n  return [red, green, blue];\n}\n",
        "README.md": "# RGB\nWrite a function that keeps red and blue and reduces green by 90, down to a minimum of 0.\n",
    },
    "tests": [
        {"name": "Yellow to orange", "input": [255, 255, 0], "expected": [255, 165, 0]},
        {"name": "Different pixel", "input": [240, 200, 10], "expected": [240, 110, 10]},
        {"name": "Channel floor", "input": [30, 20, 100], "expected": [30, 0, 100]},
    ],
}


class Draft(BaseModel):
    plan: str | None = Field(default=None,max_length=900)
    revision: int = Field(ge=0)
    files: dict[str, str]


class Run(BaseModel):
    revision: int = Field(ge=1)
    action: Literal["preview", "test", "command"]
    attempt: UUID
    command: str = Field(default="", max_length=500)


def check_paths(files):
    if not files or len(files) > 24 or sum(len(text.encode()) for text in files.values()) > 250_000:
        raise HTTPException(422, "The workspace supports up to 24 files and 250 KB")
    for name in files:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name or path.as_posix() != name or path.name in {"", "."}:
            raise HTTPException(422, "Enter a relative project file name")


def configuration(scene):
    rubric = scene["payload"]["rubric"] or {}
    raw = RGB if rubric.get("runtime") == "eduagent-rgb" else rubric.get("workspace")
    if not raw:
        raise HTTPException(404, "This project has no code workspace")
    config = Configuration.model_validate(raw)
    check_paths(config.files)
    test_names = {item.name for item in config.tests}
    if any(not names or not set(names) <= test_names for names in config.stages.values()):
        raise HTTPException(422, "Each milestone must reference configured project tests")
    if config.entry not in config.files or (config.preview and config.preview not in config.files):
        raise HTTPException(422, "Set the project entry and preview to existing files")
    return config


def view(session, scene, config):
    data = session.state.get(scene["id"], {})
    saved = data.get("workspace", {})
    files = config.files
    if not saved and (rule := (data.get("rgb") or {}).get("draft", {}).get("rule")):
        deltas = json.dumps([rule["red"], rule["green"], rule["blue"]])
        files = {**files, config.entry:
                 f"export default function adjust(pixel) {{\n  const delta = {deltas};\n"
                 "  return pixel.map((value, index) => Math.max(0, Math.min(255, value + delta[index])));\n}\n"}
    state = (data.get("rgb") or {}).get("state") or data.get("workbench_state") or {}
    stage = state.get("position", {}).get("milestoneId") or next(iter(config.stages), "build")
    stages = [m["id"] for m in scene["payload"].get("milestones", []) if m["id"] in config.stages]
    stages = stages or list(config.stages)
    if not state and stages:
        stage = stages[0]
    return {"revision": 0, "files": files, "entry": config.entry, "preview": config.preview,
            "runs": [], **saved, "stage": stage, "stages": stages,
            "learning_report": data.get("learning_report") or (data.get("rgb") or {}).get("learning_report")}


def assert_current(session, document, scene):
    if session.status != "active" or document["scenes"][session.scene_index]["id"] != scene["id"]:
        raise HTTPException(409, "Open the project scene before running its workspace")


def save_view(session, scene, data):
    key = scene["id"]
    session.state = {**session.state, key: {**session.state.get(key, {}), "workspace": data}}


def completed(session, scene):
    state = session.state.get(scene["id"], {})
    return ((state.get("rgb") or {}).get("state") or state.get("workbench_state") or {}).get("status") == "completed"


@router.get(PATH)
async def read_workspace(session_id: UUID, scene_id: UUID, actor: UUID = Depends(current_user_id),
                         db: AsyncSession = Depends(get_db)):
    session, _, scene = await project(db, session_id, scene_id, actor)
    return {**view(session, scene, configuration(scene)), "completed": completed(session, scene)}


@router.patch(PATH)
async def save_workspace(session_id: UUID, scene_id: UUID, draft: Draft, actor: UUID = Depends(current_user_id),
                         db: AsyncSession = Depends(get_db)):
    session, document, scene = await project(db, session_id, scene_id, actor, for_update=True)
    assert_current(session, document, scene)
    config = configuration(scene)
    saved = view(session, scene, config)
    if draft.revision != saved["revision"] or completed(session, scene):
        raise HTTPException(409, "Reload the workspace before saving")
    check_paths(draft.files)
    if config.entry not in draft.files or (config.preview and config.preview not in draft.files):
        raise HTTPException(422, "Keep the project entry and preview in the workspace")
    if draft.plan is not None:
        saved["plan"] = draft.plan.strip()
    saved.update(revision=draft.revision + 1, files=draft.files)
    save_view(session, scene, saved)
    await db.commit()
    return saved


@router.post(PATH)
async def run_workspace(session_id: UUID, scene_id: UUID, work: Run, actor: UUID = Depends(current_user_id),
                        db: AsyncSession = Depends(get_db)):
    session, document, scene = await project(db, session_id, scene_id, actor)
    assert_current(session, document, scene)
    config = configuration(scene)
    saved = view(session, scene, config)
    attempt = str(work.attempt)
    if previous := next((run for run in saved["runs"] if run["attempt"] == attempt), None):
        return {**saved, "latest": previous, "completed": completed(session, scene)}
    if work.revision != saved["revision"]:
        raise HTTPException(409, "Save the current revision before running")
    if work.action == "test" and completed(session, scene):
        raise HTTPException(409, "This project has already been completed")
    await db.commit()
    if saved["stage"] in config.stages:
        names = config.stages[saved["stage"]]
        config = config.model_copy(update={"tests": [test for test in config.tests if test.name in names]})
    running_stage = saved["stage"]
    result = await execute(saved["files"], config, work.action, work.command)
    session, document, scene = await project(db, session_id, scene_id, actor, for_update=True)
    await db.refresh(session)
    assert_current(session, document, scene)
    saved = view(session, scene, config)
    if previous := next((run for run in saved["runs"] if run["attempt"] == attempt), None):
        return {**saved, "latest": previous, "completed": completed(session, scene)}
    if work.revision != saved["revision"] or running_stage != saved["stage"]:
        raise HTTPException(409, "The saved revision changed during execution")
    if work.action == "test" and completed(session, scene):
        raise HTTPException(409, "This project has already been completed")
    changed_files = result.pop("files", None)
    if changed_files is not None and changed_files != saved["files"] and not completed(session, scene):
        if config.entry in changed_files and (not config.preview or config.preview in changed_files):
            check_paths(changed_files)
            saved.update(files=changed_files, revision=saved["revision"] + 1)
        else:
            result["stderr"] += "\nThe project entry and preview cannot be removed."
    latest = {"stage": saved["stage"], "attempt": attempt, "revision": saved["revision"], "action": work.action,
              **({"command": work.command} if work.action == "command" else {}), **result}
    saved["runs"] = [latest, *saved["runs"]][:16]
    trace = await record_assessment(db, session, document, scene, actor, saved, latest) if work.action == "test" else None
    save_view(session, scene, saved)
    await db.commit()
    if trace:
        saved.update(view(session, scene, config))
        await trace_recorder.success(trace_id=trace, output_json=latest)
    return {**saved, "latest": latest, "completed": completed(session, scene)}


async def record_assessment(db, session, document, scene, actor, workspace, latest):
    scene_id = scene["id"]
    data = session.state.get(scene_id, {})
    rgb = (scene["payload"]["rubric"] or {}).get("runtime") == "eduagent-rgb"
    current = (data.get("rgb") or {}) if rgb else {}
    state = current.get("state") if rgb else data.get("workbench_state")
    if rgb and (state or {}).get("position", {}).get("milestoneId") != "build":
        raise HTTPException(409, "Finish the channel plan before testing the implementation")
    stages = RGB_STAGES if rgb else workspace.get("stages") or ["build"]
    evaluation = progress(stages, state, latest["passed"])
    # Count actual instructor replies on this project. A clean retry after a hint is still assisted.
    from sqlalchemy import select, func
    from services.agent_service.app.models import ClassroomEvent
    assists = await db.scalar(select(func.count()).select_from(ClassroomEvent).where(
        ClassroomEvent.session_id == session.id, ClassroomEvent.type == "agent.action",
        ClassroomEvent.payload["scene_id"].as_string() == scene_id))
    prior_tests = (data.get("learning_report") or {}).get("acceptance",{}).get("attempts",0)
    evaluation["learning_report"]["acceptance"] = {
        "attempts":prior_tests+1, "help_turns":assists, "revision":latest["revision"],
        "passed":evaluation["state"]["status"]=="completed",
        "checks":len(latest["checks"]),"passed_checks":sum(c["passed"] for c in latest["checks"])}

    if rgb:
        data = {**data, "rgb": {**current, "state": evaluation["state"]}}
    else:
        data = {**data, "workbench_state": evaluation["state"]}
    session.state = {**session.state, scene_id: {**data, "learning_report": evaluation["learning_report"]}}
    course = UUID(document["course_metadata"]["course_id"])
    trace = await trace_recorder.start(trace_type="classroom", source_service="learner-service", operation="project.workspace",
                                      actor_id=actor, actor_type="student", course_id=course,
                                      course_version_id=session.course_version_id, scene_id=UUID(scene_id))
    chapter = next(item for item in document["curriculum"]["chapters"] if item["id"] == scene["chapter_id"])
    await observe(db, session=session, course=course, concept=chapter, scene=scene_id, trace=trace, kind="project",
                  score=sum(item["passed"] for item in latest["checks"]) / len(latest["checks"]),
                  detail={"task_id": latest["stage"], "phase": "practice", "attempt_id": latest["attempt"],
                          "revision": latest["revision"], "project_help":assists})
    return trace
