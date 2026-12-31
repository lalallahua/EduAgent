from typing import Literal
from uuid import UUID, uuid4

from eduagent_course_dsl.models import SlidePayload
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from services.course_service.app.api.routes.content import current_user_id, repository
from services.course_service.app.api.routes.revisions import accept, owned_scene
from services.course_service.app.db.session import get_db
from services.course_service.app.models.course import Chapter, Scene, ScenePayload
from services.course_service.app.services.scene_revision import (
    ContentLocale,
    ScenePatch,
    require_draft,
    snapshot,
)
from services.course_service.app.tracing.recorder import trace_recorder
from services.generation_service.app.chat import complete
from services.generation_service.app.localization import LANGUAGE_NAMES, localized_snapshot
from services.generation_service.app.narration import narrate_chapter, narration_skills
from services.generation_service.app.skill_prompts import read_skill
from services.generation_service.app.ppt_import import (
    MAX_UPLOAD,
    TemplateLayout,
    read_pptx,
    template_layout,
)

router = APIRouter()


async def upload_pages(file):
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "PPTX exceeds 10 MB")
    try:
        return await run_in_threadpool(read_pptx, content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/generation/ppt-layouts")
async def read_layouts(file: UploadFile = File(), owner: UUID = Depends(current_user_id)):
    pages = await upload_pages(file)
    layouts = template_layout(pages)
    if not layouts:
        raise HTTPException(422, "Choose a template with editable title and content areas")
    return {"layouts": [TemplateLayout.model_validate(layout) for layout in layouts],
            "skills": []}


async def append_slides(db, version_id, chapter, pages, locale):
    last_order = await db.scalar(select(func.max(Scene.order_no)).where(Scene.chapter_id == chapter))
    scenes = [
        Scene(id=uuid4(), version_id=version_id, chapter_id=chapter, title=title, order_no=order,
              scene_type="slide", revision=1, content_locale=locale)
        for order, (title, _) in enumerate(pages, (last_order or 0) + 1)
    ]
    db.add_all(scenes)
    await db.flush()
    db.add_all([ScenePayload(scene_id=scene.id, payload_json=payload)
                for scene, (_, payload) in zip(scenes, pages, strict=True)])
    return [str(scene.id) for scene in scenes]


@router.post("/courses/{course_id}/versions/{version_id}/ppt-import", status_code=201)
async def import_ppt(
    course_id: UUID, version_id: UUID, request_id: UUID = Form(),
    chapter_id: UUID | None = Form(default=None), locale: ContentLocale = Form(default="zh-CN"),
    file: UploadFile = File(), owner: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db),
):
    version = await repository.get_version_for_owner(db, course_id=course_id, version_id=version_id, owner_id=owner)
    if version is None:
        raise HTTPException(404, "Course version not found")
    await db.commit()
    pages = await upload_pages(file)
    version = await require_draft(db, version.id, for_update=True)
    imports = dict(version.generation_metadata.get("ppt_imports", {}))
    if str(request_id) in imports:
        return imports[str(request_id)]
    if chapter_id is not None:
        chapter = await db.get(Chapter, chapter_id)
        if chapter is None or chapter.version_id != version.id:
            raise HTTPException(404, "Chapter not found in this draft")
    else:
        last = await db.scalar(select(func.max(Chapter.order_no)).where(Chapter.version_id == version.id))
        chapter = Chapter(id=uuid4(), version_id=version.id, order_no=(last or 0) + 1,
                          title="导入的课件" if locale == "zh-CN" else "Imported slides")
        db.add(chapter)
        await db.flush()
    payloads = [
        (page.title, SlidePayload(elements=page.elements, narration=page.narration,
                                  canvas_background=page.background, import_warnings=sorted(page.warnings))
         .model_dump(mode="json"))
        for page in pages
    ]
    scene_ids = await append_slides(db, version.id, chapter.id, payloads, locale)
    result = {
        "scene_ids": scene_ids, "skills": [],
        "warnings": [{"scene_id": scene_id, "page": index, "items": sorted(page.warnings)}
                     for index, (page, scene_id) in enumerate(zip(pages, scene_ids, strict=True), 1) if page.warnings],
    }
    trace_id = await trace_recorder.start(
        trace_type="course_mutation", source_service="generation-service", operation="ppt.import",
        actor_type="teacher", actor_id=owner, course_id=course_id, course_version_id=version.id,
        input_json={"pages": len(pages), "skills": result["skills"]},
    )
    imports[str(request_id)] = result
    version.generation_metadata = {**version.generation_metadata, "ppt_imports": dict(list(imports.items())[-40:])}
    await db.commit()
    await trace_recorder.success(trace_id=trace_id, output_json=result)
    return result


class SlideOperation(BaseModel):
    base_revision: int = Field(ge=1)
    locale: ContentLocale = "zh-CN"


class SlideMove(SlideOperation):
    direction: Literal["up", "down"]


@router.delete("/scenes/{scene_id}", status_code=204)
async def delete_slide(scene_id: UUID, request: SlideOperation, owner: UUID = Depends(current_user_id),
                       db: AsyncSession = Depends(get_db)):
    scene, _ = await owned_scene(scene_id, owner, db)
    await require_draft(db, scene.version_id, for_update=True)
    await db.refresh(scene)
    if scene.scene_type != "slide" or scene.revision != request.base_revision:
        raise HTTPException(409, "Reload the slide before deleting it")
    await db.delete(scene)
    await db.commit()


class ClaimIssue(BaseModel):
    claim: str = Field(min_length=1, max_length=500)
    status: Literal["contradicted", "unsupported", "missing_context"]
    suggested_revision: str = Field(max_length=700)
    evidence_indices: list[int] = Field(default_factory=list, max_length=8)


class SlideFactCheck(BaseModel):
    issues: list[ClaimIssue] = Field(default_factory=list, max_length=10)


@router.post("/scenes/{scene_id}/fact-check")
async def check_slide(scene_id: UUID, request: SlideOperation, owner: UUID = Depends(current_user_id),
                      db: AsyncSession = Depends(get_db)):
    scene, payload = await owned_scene(scene_id, owner, db)
    version = await require_draft(db, scene.version_id)
    if scene.scene_type != "slide" or scene.revision != request.base_revision:
        raise HTTPException(409, "Reload the slide before checking its references")
    metadata = version.generation_metadata
    concept = next((item for item in metadata.get("concepts", []) if item["id"] == str(scene.chapter_id)), {})
    original = snapshot(scene, payload)
    ids = original["payload"].get("evidence_ids")
    ids = concept.get("evidence_ids", []) if ids is None else ids
    evidence = [item for item in metadata.get("evidence_manifest", []) if item["evidence_id"] in ids][:12]
    if not evidence:
        raise HTTPException(422, "This slide has no source excerpts to verify")
    await db.commit()
    trace_id = await trace_recorder.start(
        trace_type="generation", source_service="generation-service", operation="ppt.fact_check",
        actor_type="teacher", actor_id=owner, course_version_id=version.id, scene_id=scene.id,
        input_json={"skills": ["evidence-review"], "revision": scene.revision},
    )
    try:
        raw = await complete(
            read_skill("evidence-review")
            + f"\nRespond in {LANGUAGE_NAMES[request.locale]}. Examine the slide and its notes against the supplied "
            "excerpts only. Flag incorrect or unsupported claims, experimental values, units, and omitted conditions. "
            "An absent excerpt is insufficient evidence. Return JSON with an issues array and for each issue provide "
            "claim, status (contradicted, unsupported, or missing_context), suggested_revision, and evidence_indices. "
            "Use one-based evidence indices only. Return an empty issues array if no issue is identified.",
            {
                "title": original["title"], "slide": [item.get("text") for item in original["payload"]["elements"]
                                                      if item.get("text")],
                "notes": original["payload"].get("narration"),
                "excerpts": [{"index": index, "text": item["text"]} for index, item in enumerate(evidence, 1)],
            },
            structured=True, trace_id=trace_id, actor_id=owner, max_output_tokens=2400, task="review",
        )
        checked = SlideFactCheck.model_validate_json(raw)
        result = {
            "revision": scene.revision, "skills": ["evidence-review"], "issues": [
                {**issue.model_dump(exclude={"evidence_indices"}), "evidence_ids": [
                    evidence[index - 1]["evidence_id"] for index in dict.fromkeys(issue.evidence_indices)
                    if 1 <= index <= len(evidence)
                ]}
                for issue in checked.issues
            ],
        }
    except Exception as exc:
        await trace_recorder.failure(trace_id=trace_id, error=exc)
        raise HTTPException(502, "Unable to verify the slide. Retry after checking the course references.") from exc
    await trace_recorder.success(trace_id=trace_id, output_json=result)
    return result


@router.post("/scenes/{scene_id}/position")
async def move_slide(scene_id: UUID, request: SlideMove, owner: UUID = Depends(current_user_id),
                     db: AsyncSession = Depends(get_db)):
    scene, _ = await owned_scene(scene_id, owner, db)
    await require_draft(db, scene.version_id, for_update=True)
    await db.refresh(scene)
    if scene.scene_type != "slide" or scene.revision != request.base_revision:
        raise HTTPException(409, "Reload the slide before reordering")
    ordered = (await db.scalars(select(Scene).where(Scene.chapter_id == scene.chapter_id)
                                .order_by(Scene.order_no))).all()
    current = next(index for index, item in enumerate(ordered) if item.id == scene_id)
    target = current + (-1 if request.direction == "up" else 1)
    if not 0 <= target < len(ordered):
        raise HTTPException(422, "The slide is already at the end of its chapter in this direction")
    neighbor = ordered[target]
    old_order, new_order = scene.order_no, neighbor.order_no
    scene.order_no = ordered[-1].order_no + 1
    await db.flush()
    neighbor.order_no = old_order
    await db.flush()
    scene.order_no = new_order
    await db.commit()
    return {"id": scene.id, "order_no": new_order, "skills": []}


@router.post("/scenes/{scene_id}/duplicate", status_code=201)
async def duplicate_slide(scene_id: UUID, request: SlideOperation, owner: UUID = Depends(current_user_id),
                          db: AsyncSession = Depends(get_db)):
    scene, payload = await owned_scene(scene_id, owner, db)
    await require_draft(db, scene.version_id, for_update=True)
    await db.refresh(scene)
    await db.refresh(payload)
    if scene.scene_type != "slide" or scene.revision != request.base_revision:
        raise HTTPException(409, "Reload the slide before making a copy")
    result = await append_slides(db, scene.version_id, scene.chapter_id,
                                 [(scene.title, payload.payload_json)], scene.content_locale)
    await db.commit()
    return {"id": result[0], "skills": []}


@router.post("/scenes/{scene_id}/narration")
async def regenerate_notes(scene_id: UUID, request: SlideOperation, owner: UUID = Depends(current_user_id),
                           db: AsyncSession = Depends(get_db)):
    scene, payload = await owned_scene(scene_id, owner, db)
    version = await require_draft(db, scene.version_id)
    if scene.scene_type != "slide" or scene.revision != request.base_revision:
        raise HTTPException(409, "Reload the slide before writing speaker notes")
    metadata = version.generation_metadata
    concept = next((item for item in metadata.get("concepts", []) if item["id"] == str(scene.chapter_id)), {})
    chapter = await db.get(Chapter, scene.chapter_id)
    await db.commit()
    original = await localized_snapshot(scene, payload, request.locale, owner)
    slide = {"id": str(scene.id), **original, "payload": dict(original["payload"])}
    evidence_ids = slide["payload"].get("evidence_ids") or concept.get("evidence_ids", [])
    evidence = [item for item in metadata.get("evidence_manifest", []) if item["evidence_id"] in evidence_ids]
    trace_id = await trace_recorder.start(
        trace_type="generation", source_service="generation-service", operation="ppt.narration",
        actor_type="teacher", actor_id=owner, course_version_id=version.id, scene_id=scene.id,
        input_json={"skills": narration_skills(concept.get("teaching_style")), "base_revision": request.base_revision},
    )
    try:
        await narrate_chapter(
            [slide], chapter=chapter.title, objective=concept.get("objective", original["title"]),
            language=LANGUAGE_NAMES[request.locale], evidence=evidence,
            trace_id=trace_id, actor_id=owner, mode=metadata.get("ppt_mode", "course"),
            teaching_style=concept.get("teaching_style"),
        )
        if slide["payload"]["narration"] == original["payload"].get("narration") and not original["payload"].get("narration_stale"):
            result = {"revision": scene.revision, **snapshot(scene, payload)}
        else:
            slide["payload"]["narration_stale"] = False
            result = await accept(
                db, scene, payload, ScenePatch(title=slide["title"], payload=slide["payload"]),
                request.base_revision, owner, content_locale=request.locale, refresh_narration=True,
            )
    except Exception as exc:
        await trace_recorder.failure(trace_id=trace_id, error=exc)
        raise
    await trace_recorder.success(trace_id=trace_id, output_json={"revision": result["revision"]})
    return result
