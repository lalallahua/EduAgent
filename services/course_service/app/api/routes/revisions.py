from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from services.course_service.app.api.routes.content import current_user_id, repository
from services.course_service.app.db.session import get_db
from services.course_service.app.models.course import Scene, SceneRevision
from services.course_service.app.models.trace import Trace
from services.course_service.app.services.course_document import assemble_course_document
from services.course_service.app.services.scene_revision import (
    ContentLocale,
    ManualRevision,
    ScenePatch,
    apply_patch,
    require_draft,
    scene_diff,
)
from services.course_service.app.tracing.recorder import trace_recorder

router = APIRouter()


async def owned_scene(scene_id: UUID, owner_id: UUID, db: AsyncSession):
    scene = await repository.get_scene_for_owner(db, scene_id=scene_id, owner_id=owner_id)
    if scene is None:
        raise HTTPException(404, "Scene not found")
    return scene


async def accept(
    db, scene, payload, patch, base_revision, owner_id, proposal_id=None,
    *, content_locale: ContentLocale | None = None, refresh_narration: bool = False,
):
    await require_draft(db, scene.version_id, for_update=True)
    if scene.revision != base_revision:
        raise HTTPException(409, "Scene has a newer revision. Reload it and retry.")
    before, after = apply_patch(scene, payload, patch)
    if scene.scene_type == "slide":
        old, new = before["payload"], after["payload"]
        if not refresh_narration and old.get("narration") and old["narration"] == new.get("narration"):
            new["narration_stale"] = bool(
                old.get("narration_stale") or before["title"] != after["title"]
                or slide_content(old) != slide_content(new),
            )
        elif new.get("narration"):
            new["narration_stale"] = False
    revision = base_revision + 1
    previous_locale = scene.content_locale
    updated = await db.execute(
        update(Scene).where(Scene.id == scene.id, Scene.revision == base_revision)
        .values(title=after["title"], revision=revision, content_locale=content_locale),
    )
    if updated.rowcount != 1:
        raise HTTPException(409, "Scene has a newer revision. Reload it and retry.")
    diff = scene_diff(before, after)
    payload.payload_json = after["payload"]
    db.add(SceneRevision(
        scene_id=scene.id, revision=revision, actor_id=owner_id,
        actor_type="ai" if proposal_id else "teacher",
        patch_json={
            "original": before, "corrected": after, "accepted": after, "diff": diff,
            "proposal_id": str(proposal_id) if proposal_id else None,
            "content_locale": content_locale,
            "previous_content_locale": previous_locale,
        },
    ))
    trace_id = await trace_recorder.start(
        parent_trace_id=proposal_id, trace_type="course_mutation", source_service="course-service",
        operation="scene.approve_revision", actor_type="teacher", actor_id=owner_id,
        course_version_id=scene.version_id, scene_id=scene.id,
        input_json={"base_revision": base_revision, "diff": diff},
    )
    try:
        await db.commit()
    except Exception as exc:
        await trace_recorder.failure(trace_id=trace_id, error=exc)
        raise
    await trace_recorder.success(trace_id=trace_id, output_json={"revision": revision})
    return {"revision": revision, "diff": diff, "trace_id": trace_id, **after}


def slide_content(payload):
    return [(element.get("type"), element.get("text"), element.get("paragraph"), element.get("src"))
            for element in payload.get("elements", [])]


@router.patch("/scenes/{scene_id}")
async def patch_scene(
    scene_id: UUID, changes: ManualRevision, owner_id: UUID = Depends(current_user_id),
    db: AsyncSession = Depends(get_db),
):
    scene, payload = await owned_scene(scene_id, owner_id, db)
    return await accept(
        db, scene, payload, changes, changes.base_revision, owner_id, content_locale=changes.content_locale,
    )


@router.get("/scenes/{scene_id}/revisions")
async def revisions(
    scene_id: UUID, owner_id: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db),
):
    await owned_scene(scene_id, owner_id, db)
    rows = await db.scalars(select(SceneRevision).where(
        SceneRevision.scene_id == scene_id,
    ).order_by(SceneRevision.revision.desc()))
    return [
        {"revision": row.revision, "actor_type": row.actor_type, "created_at": row.created_at,
         **row.patch_json} for row in rows
    ]


@router.post("/scenes/{scene_id}/revisions/{proposal_id}/approve")
async def approve(
    scene_id: UUID, proposal_id: UUID, owner_id: UUID = Depends(current_user_id),
    db: AsyncSession = Depends(get_db),
):
    scene, payload = await owned_scene(scene_id, owner_id, db)
    proposal = await db.get(Trace, proposal_id)
    if (
        proposal is None or proposal.actor_id != owner_id or proposal.scene_id != scene_id
        or proposal.operation != "scene.propose_patch" or proposal.status != "success"
    ):
        raise HTTPException(404, "Proposal not found")
    data = proposal.output_json
    return await accept(
        db, scene, payload, ScenePatch.model_validate(data["corrected"]),
        data["base_revision"], owner_id, proposal.id, content_locale=data.get("content_locale"),
    )


@router.post("/courses/{course_id}/versions/{version_id}/publish")
async def publish(
    course_id: UUID, version_id: UUID, owner_id: UUID = Depends(current_user_id),
    db: AsyncSession = Depends(get_db),
):
    version = await repository.get_version_for_owner(
        db, course_id=course_id, version_id=version_id, owner_id=owner_id,
    )
    if version is None:
        raise HTTPException(404, "Course version not found")
    version = await require_draft(db, version_id, for_update=True)
    document = await assemble_course_document(
        db, course_id=course_id, version_id=version_id, owner_id=owner_id,
    )
    if not document.scenes:
        raise HTTPException(422, "Add a scene before publishing")
    if any(scene.type == "slide" and scene.payload.narration_stale for scene in document.scenes):
        raise HTTPException(422, "Review or regenerate the speaker notes marked for review before publishing")
    version.state = "published"
    await db.commit()
    return {"version_id": version.id, "state": version.state}
