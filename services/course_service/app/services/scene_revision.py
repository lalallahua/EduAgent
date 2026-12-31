from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from services.course_service.app.models.course import CourseVersion, Scene, ScenePayload
from services.course_service.app.services.course_document import SCENE_MODEL_MAP

ContentLocale = Literal["zh-CN", "en"]


class ScenePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    payload: dict | None = None


class ManualRevision(ScenePatch):
    base_revision: int = Field(ge=1)
    content_locale: ContentLocale | None = None


def snapshot(scene: Scene, payload: ScenePayload) -> dict:
    return {"title": scene.title, "payload": payload.payload_json}


def apply_patch(
    scene: Scene, payload: ScenePayload, patch: ScenePatch, *, original: dict | None = None,
) -> tuple[dict, dict]:
    before = original if original is not None else snapshot(scene, payload)
    after = {**before, **patch.model_dump(include={"title", "payload"}, exclude_none=True)}
    try:
        valid = SCENE_MODEL_MAP[scene.scene_type].model_validate({
            **after, "id": scene.id, "chapter_id": scene.chapter_id,
            "type": scene.scene_type, "order_no": scene.order_no,
        })
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_input=False, include_context=False)) from exc
    after = valid.model_dump(mode="json", include={"title", "payload"})
    if before == after:
        raise HTTPException(422, "No scene changes")
    return before, after


def scene_diff(before: dict, after: dict) -> list[dict]:
    return [
        {"op": "replace", "path": f"/{key}", "before": value, "value": after[key]}
        for key, value in before.items() if value != after[key]
    ]


async def require_draft(db: AsyncSession, version_id: UUID, *, for_update: bool = False):
    version = await db.get(CourseVersion, version_id, with_for_update=for_update)
    if version.state != "draft":
        raise HTTPException(409, "This version is no longer a draft")
    return version
