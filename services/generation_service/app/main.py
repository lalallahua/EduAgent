from asyncio import create_task, gather, wait
from contextlib import aclosing
from logging import getLogger
from uuid import UUID, uuid4

from eduagent_course_dsl import CourseDocument
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from services.course_service.app.api.routes.content import current_user_id, incoming_trace_id
from services.course_service.app.api.routes.revisions import owned_scene
from services.course_service.app.db.session import AsyncSessionLocal, get_db
from services.course_service.app.models.course import (
    Course,
    CourseVersion,
)
from services.course_service.app.models.trace import Trace
from services.course_service.app.services.scene_revision import (
    ContentLocale,
    ScenePatch,
    apply_patch,
    require_draft,
    scene_diff,
    snapshot,
)
from services.course_service.app.services.workflow_stream import event_stream, sse
from services.course_service.app.tracing.recorder import trace_recorder
from services.export_service.app.jobs import enqueue_export
from services.generation_service.app.chat import complete
from services.generation_service.app.author import Command, propose as propose_edit, transform
from services.generation_service.app.graph import (
    DraftRequest,
    GenerationState,
    OutlineRequest,
    course_generation_graph,
)
from services.generation_service.app.localization import LANGUAGE_NAMES, localized_snapshot
from services.generation_service.app.skill_prompts import design_guides
from services.generation_service.app.ppt_theme import extract_theme
from services.generation_service.app.ppt_workspace import router as ppt_workspace
from services.generation_service.app.skill_prompts import PPT_NARRATION_SKILL, ppt_skill, read_skill
from services.generation_service.app.tasks import insert_chapters
from services.generation_service.app.tasks import router as learning
from services.harness_runtime.app.providers import providers

app = FastAPI(title="EduAgent Generation Service")
app.include_router(ppt_workspace)
app.include_router(learning)
logger = getLogger(__name__)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "generation-service"}


@app.post("/generation/ppt-theme")
async def read_ppt_theme(file: UploadFile = File(), actor: UUID = Depends(current_user_id)):
    limit = 10 * 1024 * 1024
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, "PPT template exceeds 10 MB")
    try:
        return await run_in_threadpool(extract_theme, content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


async def owned_course(db, course_id, owner_id):
    course = await db.scalar(select(Course).where(Course.id == course_id, Course.owner_id == owner_id))
    if course is None:
        raise HTTPException(404, "Course not found")
    return course


async def save_document(
    document: CourseDocument, owner_id: UUID, parent_id: UUID | None = None,
    *, content_locale: ContentLocale | None = None, new_course: bool = False, edit_base=None,
) -> dict:
    meta = document.course_metadata
    async with AsyncSessionLocal.begin() as db:
        if new_course:
            course = Course(id=meta.course_id, owner_id=owner_id, title=meta.title, description=meta.description)
            db.add(course)
            await db.flush()
            last_number = 0
        else:
            course = await db.scalar(
                select(Course).where(Course.id == meta.course_id, Course.owner_id == owner_id)
                .with_for_update(),
            )
            if edit_base is not None:
                from services.course_service.app.services.course_document import assemble_course_document
                if course.current_version_id != parent_id:
                    raise HTTPException(409,"The current draft changed")
                await require_draft(db,parent_id,for_update=True)
                latest = await assemble_course_document(db,course_id=course.id,version_id=parent_id,owner_id=owner_id)
                if latest != edit_base:
                    raise HTTPException(409,"Content changed during generation. Reload before editing.")
            last_number = await db.scalar(select(func.max(CourseVersion.version_no)).where(
                CourseVersion.course_id == course.id,
            ))
        version = CourseVersion(
            id=meta.version_id, course_id=course.id, version_no=(last_number or 0) + 1,
            parent_version_id=parent_id or course.current_version_id, state="draft",
            generation_metadata={
                **({"author_edit":True} if edit_base is not None else {}),
                "concepts": document.curriculum.concepts, "agent_roster": document.agent_roster,
                "evidence_manifest": document.evidence_manifest,
                "ppt_mode": meta.ppt_mode,
                "ppt_title": meta.ppt_title,
                "ppt_theme": meta.ppt_theme.model_dump() if meta.ppt_theme else None,
            },
        )
        db.add(version)
        await db.flush()
        await insert_chapters(db, document, version.id, content_locale)
        course.current_version_id = version.id
        return {
            "version_id": str(version.id), "version_no": version.version_no,
            "scene_revisions": [{"scene_id": str(scene.id), "revision": 1} for scene in document.scenes],
        }


async def execute_generation(course, owner_id, request, draft, request_trace_id):
    phase = "draft" if draft else "outline"
    trace_id = await trace_recorder.start(
        trace_id=request_trace_id, parent_trace_id=draft.outline_trace_id if draft else None,
        trace_type="generation", source_service="generation-service",
        operation=f"generation.{phase}", actor_type="teacher", actor_id=owner_id,
        course_id=course.id, input_json=request.model_dump(mode="json"),
    )
    state: GenerationState = {
        "phase": phase, "request": request.model_dump(mode="json"), "owner_id": owner_id, "trace_id": trace_id,
        "metadata": {
            "course_id": str(course.id), "version_id": str(uuid4()), "version_no": 1,
            "title": course.title, "description": course.description, "state": "draft",
        },
    }
    if draft:
        state["outline"] = draft.outline.model_dump()
    yield sse("generation.started", {"trace_id": trace_id, "phase": phase})
    try:
        async for update in course_generation_graph.astream(state, stream_mode="updates"):
            for node, changes in update.items():
                state.update(changes)
                yield sse("generation.progress", {"node": node, "attempt": state.get("attempt", 0)})
        if state["errors"]:
            raise ValueError("Generated content failed DSL validation after repair")
        if draft:
            document = CourseDocument.model_validate(state["document"])
            result = await save_document(document, owner_id, content_locale=request.locale)
            document.course_metadata.version_no = result["version_no"]
            try:
                async with AsyncSessionLocal() as db:
                    job = await enqueue_export(db, document, owner_id, "pptx", request.locale or "zh-CN",
                                               parent_trace_id=trace_id)
                result["ppt_export_id"] = str(job.id)
            except Exception:
                logger.exception("Could not queue PPT export for version %s", document.course_metadata.version_id)
                result["ppt_export_error"] = "The draft is saved. Start PPT generation from the course studio."
            await trace_recorder.event(
                trace_id=trace_id, seq=state["attempt"] * 3 + 3,
                event_type="generation.final_revision", node="persist", payload_json=result,
            )
        else:
            result = {"outline": state["outline"]}
        await trace_recorder.success(trace_id=trace_id, output_json=result)
        yield sse("generation.completed", {"trace_id": trace_id, **result})
    except Exception as exc:  # noqa: BLE001 - report failures on the already open SSE stream
        await trace_recorder.failure(trace_id=trace_id, error=exc)
        yield sse("generation.failed", {"trace_id": trace_id, "detail": str(exc)})


def generation_stream(events):
    async def stream():
        async with aclosing(events):
            while True:
                pending = create_task(anext(events, None))
                try:
                    while not pending.done():
                        finished, _ = await wait((pending,), timeout=10)
                        if not finished:
                            yield ": generating\n\n"
                    event = await pending
                finally:
                    if not pending.done():
                        pending.cancel()
                        await gather(pending, return_exceptions=True)
                if event is None:
                    return
                yield event

    return event_stream(stream())


@app.post("/courses/{course_id}/generation/outline")
async def outline(
    course_id: UUID, request: OutlineRequest, owner_id: UUID = Depends(current_user_id),
    trace_id: UUID | None = Depends(incoming_trace_id), db: AsyncSession = Depends(get_db),
):
    course = await owned_course(db, course_id, owner_id)
    await db.commit()
    return generation_stream(execute_generation(course, owner_id, request, None, trace_id))


@app.post("/courses/{course_id}/generation/draft")
async def draft(
    course_id: UUID, request: DraftRequest, owner_id: UUID = Depends(current_user_id),
    trace_id: UUID | None = Depends(incoming_trace_id), db: AsyncSession = Depends(get_db),
):
    course = await owned_course(db, course_id, owner_id)
    if request.outline_trace_id:
        parent = await db.get(Trace, request.outline_trace_id)
        if (
            parent is None or parent.course_id != course_id or parent.actor_id != owner_id
            or parent.operation != "generation.outline" or parent.status != "success"
        ):
            raise HTTPException(404, "Outline trace not found")
        if (parent.input_json or {}).get("ppt_mode", "course") != request.request.ppt_mode:
            raise HTTPException(422, "Generate a new outline after changing the PPT type.")
        if any((parent.input_json or {}).get(key) != getattr(request.request, key)
               for key in ("duration_minutes", "teacher_reference") if getattr(request.request, key)):
            raise HTTPException(422, "Generate a new outline after changing the teaching plan.")
    await db.commit()
    return generation_stream(execute_generation(course, owner_id, request.request, request, trace_id))


@app.get("/scenes/{scene_id}/localized")
async def scene_in_language(
    scene_id: UUID, locale: ContentLocale, owner_id: UUID = Depends(current_user_id),
    db: AsyncSession = Depends(get_db),
):
    scene, payload = await owned_scene(scene_id, owner_id, db)
    await db.commit()
    document = await localized_snapshot(scene, payload, locale, owner_id)
    return {
        "id": scene.id, "type": scene.scene_type, "chapter_id": scene.chapter_id,
        "order_no": scene.order_no, "revision": scene.revision, **document,
    }


class ProposalRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)
    locale: ContentLocale | None = None
    element_ids: list[str] = Field(default_factory=list, max_length=40)


@app.post("/scenes/{scene_id}/proposals")
async def propose(
    scene_id: UUID, request: ProposalRequest, owner_id: UUID = Depends(current_user_id),
    db: AsyncSession = Depends(get_db),
):
    scene, payload = await owned_scene(scene_id, owner_id, db)
    version = await require_draft(db, scene.version_id)
    await db.commit()
    prompt = (
        "Act as a course scene editor. Return a JSON patch object with optional title and payload "
        "fields. For a changed payload, return the entire payload, preserving unrelated content, "
        "element IDs, geometry, and the scene type. Follow the teacher instruction and use the "
        "language of the scene unless asked otherwise."
    )
    original = (
        await localized_snapshot(scene, payload, request.locale, owner_id)
        if request.locale else snapshot(scene, payload)
    )
    if request.locale:
        prompt += f" Write the revised content in {LANGUAGE_NAMES[request.locale]} and preserve proper names."
    skills = ()
    if scene.scene_type == "slide":
        deck_skill = ppt_skill(version.generation_metadata.get("ppt_mode", "course"))
        refs, rules = design_guides({"ppt_mode":version.generation_metadata.get("ppt_mode","course")},"draft")
        skills = (PPT_NARRATION_SKILL, deck_skill, *refs)
        prompt += (
            " When revising narration, apply the narration skill and separate its paragraphs with blank lines. "
            "Keep existing element-to-paragraph links for localized and ordinary edits.\n\n"
            + read_skill(PPT_NARRATION_SKILL)
            + "\n\nFor visible slide content, follow this design guide.\n"
            + read_skill(deck_skill)
            + rules
        )
    if request.element_ids:
        prompt += "\nChange only the selected elements. Keep their IDs. Preserve other fields."
    selected = set(request.element_ids)
    original_elements = original["payload"].get("elements", [])
    if selected and (scene.scene_type != "slide" or not selected.issubset({item.get("id") for item in original_elements})):
        raise HTTPException(422, "Select editable elements on this slide")
    data = {
        "instruction": request.instruction, "type": scene.scene_type,
        "selected_element_ids": request.element_ids,
        "scene": {**original, "payload": {**original["payload"], "elements": [
            {key: value for key, value in item.items() if key != "src"} for item in original_elements
        ]}} if scene.scene_type == "slide" else original,
    }
    trace_id = await trace_recorder.start(
        trace_type="generation", source_service="generation-service", operation="scene.propose_patch",
        actor_type="teacher", actor_id=owner_id, scene_id=scene.id, course_version_id=scene.version_id,
        input_json={"model": providers()[0].model, "system": prompt, "input": data,
                    "skills": skills},
    )
    try:
        raw = await complete(prompt, data, structured=True, trace_id=trace_id, actor_id=owner_id, task="slides" if skills else "chat")
        await trace_recorder.event(
            trace_id=trace_id, seq=1, event_type="generation.raw_output", node="scene_patch",
            payload_json={"content": raw},
        )
        patch = ScenePatch.model_validate_json(raw)
        if patch.payload is not None and scene.scene_type == "slide":
            updates = {item.get("id"): item for item in patch.payload.get("elements", [])}
            if selected:
                editable = {"text", "x", "y", "width", "height", "rotation", "fill", "fontSize", "color", "bold"}
                patch = ScenePatch(payload={**original["payload"], "elements": [
                    {**item, **{key: value for key, value in updates.get(item.get("id"), {}).items() if key in editable}}
                    if item.get("id") in selected else item for item in original_elements
                ]})
            else:
                sources = {item.get("id"): item["src"] for item in original_elements if item.get("src")}
                for element in patch.payload.get("elements", []):
                    element.pop("src", None)
                    if element.get("id") in sources:
                        element["src"] = sources[element["id"]]
                patch.payload = {**original["payload"], **patch.payload}
        before, after = apply_patch(scene, payload, patch, original=original)
        result = {
            "proposal_id": str(trace_id), "base_revision": scene.revision, "content_locale": request.locale,
            "original": before, "corrected": after, "diff": scene_diff(before, after),
        }
        await trace_recorder.success(trace_id=trace_id, output_json=result)
        return result
    except ValidationError as exc:
        await trace_recorder.failure(trace_id=trace_id, error=exc)
        raise HTTPException(422, "Model returned an invalid scene patch") from exc
    except HTTPException as exc:
        await trace_recorder.failure(trace_id=trace_id, error=exc)
        raise
    except Exception as exc:
        await trace_recorder.failure(trace_id=trace_id, error=exc)
        raise HTTPException(502, str(exc)) from exc


@app.post("/courses/{course_id}/versions/{version_id}/author")
async def author(course_id: UUID, version_id: UUID, request: Command, owner: UUID = Depends(current_user_id),
                 db: AsyncSession = Depends(get_db)):
    from services.course_service.app.services.course_document import assemble_course_document
    scene, _ = await owned_scene(request.scene_id, owner, db)
    if scene.version_id!=version_id or scene.revision!=request.base_revision:
        raise HTTPException(409,"Scene changed. Reload before editing.")
    course = await db.scalar(select(Course).where(Course.id==course_id, Course.owner_id==owner).with_for_update())
    if not course or course.current_version_id!=version_id:
        raise HTTPException(409,"Select the current draft")
    version = await require_draft(db,version_id,for_update=True)
    if request.undo:
        if not version.generation_metadata.get("author_edit"):
            raise HTTPException(409,"No previous AI edit in this draft")
        course.current_version_id=version.parent_version_id
        await db.commit()
        return {"version_id":str(course.current_version_id),"operation":"undo"}
    if not request.instruction.strip():
        raise HTTPException(422,"Describe your edit")
    original=await assemble_course_document(db,course_id=course_id,version_id=version_id,owner_id=owner)
    await db.commit()
    index=next(i for i,s in enumerate(original.scenes) if s.id==request.scene_id)
    try:
        edit=await propose_edit(request,original.scenes[index],owner)
        changed, target=transform(original,index,edit,request.locale=="zh-CN")
    except ValidationError as exc:
        raise HTTPException(422,"Invalid course edit. Try a more specific request.") from exc
    draft=copy_content(changed)
    result=await save_document(draft,owner,parent_id=version_id,edit_base=original)
    return {**result,"scene_id":str(draft.scenes[target].id),"operation":edit.operation}


@app.post("/courses/{course_id}/versions/{version_id}/draft-copy", status_code=201)
async def draft_copy(course_id: UUID, version_id: UUID, owner: UUID = Depends(current_user_id),
                     db: AsyncSession = Depends(get_db)):
    from services.course_service.app.services.course_document import assemble_course_document

    try:
        original = await assemble_course_document(db, course_id=course_id, version_id=version_id, owner_id=owner)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    await db.commit()
    return await save_document(copy_content(original), owner, parent_id=version_id)


def copy_content(original: CourseDocument, course_id: UUID | None = None):
    doc = original.model_dump(mode="json")
    doc["course_metadata"].update(version_id=str(uuid4()), state="draft")
    if course_id is not None:
        doc["course_metadata"]["course_id"] = str(course_id)
        doc["evidence_manifest"] = []
        for item in doc["curriculum"]["concepts"]:
            item["evidence_ids"] = []
    chapter_ids = {item["id"]: str(uuid4()) for item in doc["curriculum"]["chapters"]}
    for item in doc["curriculum"]["chapters"]:
        item["id"] = chapter_ids[item["id"]]
    for item in doc["curriculum"]["concepts"]:
        if item.get("id") in chapter_ids:
            item["id"] = chapter_ids[item["id"]]
    for item in doc["scenes"]:
        item.update(id=str(uuid4()), chapter_id=chapter_ids[item["chapter_id"]])
    return CourseDocument.model_validate(doc)


@app.post("/catalog/{course_id}/copy", status_code=201)
async def copy_public_course(course_id: UUID, actor: UUID = Depends(current_user_id),
                             db: AsyncSession = Depends(get_db)):
    from services.course_service.app.services.course_document import assemble_course_document
    from services.course_service.app.services.public_catalog import newest_published

    latest = newest_published()
    result = (await db.execute(select(Course.owner_id, latest.c.version_id).join(
        latest, (latest.c.course_id == Course.id) & (latest.c.rank == 1),
    ).where(Course.id == course_id))).one_or_none()
    if result is None:
        raise HTTPException(404, "Published course not found")
    original = await assemble_course_document(db, course_id=course_id, version_id=result.version_id,
                                              owner_id=result.owner_id)
    await db.commit()
    new_id = uuid4()
    copy = await save_document(copy_content(original, new_id), actor, new_course=True)
    return {"course_id": new_id, **copy}
