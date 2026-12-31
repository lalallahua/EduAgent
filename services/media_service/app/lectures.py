import re
from typing import Annotated
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, tuple_
from sqlalchemy.dialects.postgresql import insert

from services.agent_service.app.models import SlideLecture
from services.course_service.app.db.session import AsyncSessionLocal
from services.course_service.app.models.course import Chapter, Scene, ScenePayload
from services.course_service.app.tracing.recorder import trace_recorder
from services.generation_service.app.localization import LANGUAGE_NAMES, localized_snapshot
from services.generation_service.app.skill_prompts import PPT_NARRATION_SKILL, read_skill
from services.harness_runtime.app.providers import complete


class Lecture(BaseModel):
    paragraphs: list[Annotated[str, Field(min_length=1, max_length=800)]] = Field(min_length=3, max_length=6)


def split_narration(text: str) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\r?\n\s*\r?\n", text) if part.strip()]
    if len(paragraphs) > 1:
        return paragraphs
    parts = re.split(r"\r?\n+|(?<=[。！？!?])\s*(?=[^\s。！？!?）”’])|(?<=\.)\s+(?=[A-Z])", text)
    return [part.strip() for part in parts if part.strip()]


async def nearby_slides(db, scene):
    chapter_order = await db.scalar(select(Chapter.order_no).where(Chapter.id == scene.chapter_id))
    key = tuple_(Chapter.order_no, Scene.order_no)
    position = tuple_(chapter_order, scene.order_no)
    slides = select(Scene.title, ScenePayload.payload_json).select_from(Scene).join(
        Chapter, Chapter.id == Scene.chapter_id,
    ).join(ScenePayload, ScenePayload.scene_id == Scene.id).where(
        Scene.version_id == scene.version_id, Scene.scene_type == "slide",
    )
    previous = (await db.execute(slides.where(key < position).order_by(
        Chapter.order_no.desc(), Scene.order_no.desc(),
    ).limit(1))).one_or_none()
    upcoming = (await db.execute(slides.where(key > position).order_by(
        Chapter.order_no, Scene.order_no,
    ).limit(1))).one_or_none()
    await db.commit()
    return {
        name: {"title": row.title, "text": [
            element["text"] for element in row.payload_json.get("elements", []) if element.get("text")
        ]} if row else None
        for name, row in (("previous_slide", previous), ("next_slide", upcoming))
    }


async def slide_lecture(db, session, scene_id: UUID, locale, actor):
    row = (await db.execute(select(Scene, ScenePayload).join(
        ScenePayload, ScenePayload.scene_id == Scene.id,
    ).where(
        Scene.id == scene_id, Scene.version_id == session.course_version_id, Scene.scene_type == "slide",
    ))).one_or_none()
    if row is None:
        raise HTTPException(404, "Slide not found")
    scene, payload = row
    await db.commit()
    document = await localized_snapshot(scene, payload, locale, actor)
    # The localized slide owns the script, even if an older player expanded it.
    notes = split_narration(document["payload"].get("narration") or "")
    if notes:
        return scene, notes, "narration"

    key = (scene.id, scene.revision, locale)
    saved = await db.get(SlideLecture, key)
    if saved and saved.paragraphs:
        await db.commit()
        return scene, saved.paragraphs, "detailed" if saved.detailed else "legacy"

    length = "about 90 to 150 Chinese characters" if locale == "zh-CN" else "about 55 to 80 English words"

    context = await nearby_slides(db, scene)
    trace = await trace_recorder.start(
        trace_type="media", source_service="media-service", operation="slide.generate_lecture",
        actor_type="student", actor_id=actor, course_version_id=session.course_version_id, scene_id=scene.id,
        input_json={"locale": locale, "revision": scene.revision, "skills": [PPT_NARRATION_SKILL]},
    )
    try:
        output = await complete(
            f"Explain this classroom slide in {LANGUAGE_NAMES[locale]} for a learner. "
            f"Return three to five paragraphs. Aim for {length} per paragraph. "
            "Use the current slide elements. "
            "The paragraph value on an element is its zero-based narration index. "
            "Return one JSON object with a paragraphs array.\n\n"
            + read_skill(PPT_NARRATION_SKILL),
            {
                "title": document["title"],
                "slide_elements": [
                    {"text": item["text"], "paragraph": item.get("paragraph")}
                    for item in document["payload"]["elements"] if item.get("text")
                ],
                **context,
            },
            structured=True, trace_id=trace, actor_id=actor,
        )
        paragraphs = Lecture.model_validate_json(output).paragraphs
        async with AsyncSessionLocal.begin() as storage:
            result = await storage.execute(insert(SlideLecture).values(
                scene_id=scene.id, revision=scene.revision, locale=locale, paragraphs=paragraphs, detailed=True,
            ).on_conflict_do_update(
                index_elements=["scene_id", "revision", "locale"],
                set_={"paragraphs": paragraphs, "detailed": True},
                where=SlideLecture.detailed.is_(False),
            ))
            if result.rowcount == 0:
                paragraphs = (await storage.get(SlideLecture, key)).paragraphs
        await trace_recorder.success(trace_id=trace, output_json={"paragraphs": len(paragraphs)})
        return scene, paragraphs, "detailed"
    except Exception as exc:
        await trace_recorder.failure(trace_id=trace, error=exc)
        raise HTTPException(502, "Unable to prepare this slide lecture") from exc
