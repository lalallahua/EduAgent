import re
from copy import deepcopy
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from services.course_service.app.db.session import AsyncSessionLocal
from services.course_service.app.models.course import SceneLocalization, SceneRevision
from services.course_service.app.services.scene_revision import ContentLocale, snapshot
from services.course_service.app.tracing.recorder import trace_recorder
from services.harness_runtime.app.providers import complete

TRANSLATABLE_SCENES = ("slide", "quiz", "pbl", "discussion")
LANGUAGE_NAMES = {"zh-CN": "Simplified Chinese", "en": "English"}
TEXT_FIELDS = {
    "explanation", "description", "feedback", "correct_feedback", "incorrect_feedback",
    "hint", "summary", "notes", "title",
}


class Translation(BaseModel):
    translations: dict[str, str]


def text_slots(document, scene_type):
    yield document, "title"
    payload = document["payload"]
    if scene_type == "slide":
        yield payload, "narration"
        for item in payload.get("elements", []):
            yield item, "text"
    elif scene_type == "quiz":
        for question in payload["questions"]:
            yield question, "stem"
            for index in range(len(question.get("options", []))):
                yield question["options"], index
            answer = question.get("answer")
            if isinstance(answer, list):
                for index in range(len(answer)):
                    yield answer, index
            else:
                yield question, "answer"
            for key in TEXT_FIELDS.intersection(question.get("rubric") or {}):
                yield question["rubric"], key
        for field in ("rubric", "feedback_policy"):
            for key in TEXT_FIELDS.intersection(payload.get(field) or {}):
                yield payload[field], key
    elif scene_type == "discussion":
        yield payload, "topic"
    elif scene_type == "pbl":
        yield payload, "goal"
        for task in payload.get("tasks", []):
            for field in ("title", "description", "milestone"):
                yield task, field
        for milestone in payload.get("milestones", []):
            for field in ("title", "name"):
                yield milestone, field
        criteria = (payload.get("rubric") or {}).get("criteria", [])
        if isinstance(criteria, list):
            for index, item in enumerate(criteria):
                if isinstance(item, dict):
                    for field in TEXT_FIELDS.intersection(item):
                        yield item, field
                else:
                    yield criteria, index


def scene_locale(text: str) -> ContentLocale:
    chinese = len(re.findall(r"[\u3400-\u9fff]", text))
    latin = len(re.findall(r"[a-zA-Z]", text))
    return "zh-CN" if chinese and chinese >= latin / 5 else "en"


def written_slots(document, scene_type):
    return [
        (node, key) for node, key in text_slots(document, scene_type)
        if (value := node[key] if isinstance(node, list) else node.get(key))
        and isinstance(value, str) and value.strip()
    ]


async def previous_translations(db, scene, source, target):
    if scene.revision == 1:
        return {}
    revision = await db.scalar(select(SceneRevision).where(
        SceneRevision.scene_id == scene.id, SceneRevision.revision == scene.revision,
    ))
    if revision is None or not (original := revision.patch_json.get("original")):
        return {}
    original_text = [node[key] for node, key in written_slots(original, scene.scene_type)]
    original_locale = revision.patch_json.get("previous_content_locale") or scene_locale(" ".join(original_text))
    other_locale = target if original_locale == source else source
    other = await db.get(SceneLocalization, (scene.id, scene.revision - 1, other_locale))
    if other is None:
        return {}
    other_text = [node[key] for node, key in written_slots(other.snapshot, scene.scene_type)]
    pairs = zip(original_text, other_text, strict=True) if original_locale == source else zip(
        other_text, original_text, strict=True,
    )
    matches: dict[str, set[str]] = {}
    for left, right in pairs:
        matches.setdefault(left, set()).add(right)
    return {phrase: next(iter(items)) for phrase, items in matches.items() if len(items) == 1}


async def localized_snapshot(scene, payload, locale: ContentLocale, actor_id: UUID) -> dict:
    original = snapshot(scene, payload)
    if scene.scene_type not in TRANSLATABLE_SCENES:
        return original
    document = deepcopy(original)
    slots = written_slots(document, scene.scene_type)
    phrases = list(dict.fromkeys(node[key] for node, key in slots))
    source = scene.content_locale or scene_locale(" ".join(phrases))
    if locale == source:
        return original

    key = (scene.id, scene.revision, locale)
    async with AsyncSessionLocal() as db:
        saved = await db.get(SceneLocalization, key)
        if saved is not None:
            return saved.snapshot
        previous = await previous_translations(db, scene, source, locale)

    missing = [phrase for phrase in phrases if phrase not in previous]
    trace_id = await trace_recorder.start(
        trace_type="generation", source_service="generation-service", operation="scene.translate",
        actor_id=actor_id, scene_id=scene.id, course_version_id=scene.version_id,
        input_json={"source": source, "target": locale, "revision": scene.revision},
    )
    try:
        replacements = dict(previous)
        if missing:
            numbered = {str(index): phrase for index, phrase in enumerate(missing)}
            instruction = (
                f"Translate the educational text into {LANGUAGE_NAMES[locale]}. "
                "Preserve proper nouns, original product names, APIs, acronyms, formulas, and code "
                "where translating them would alter the term. Preserve the distinctions between answer choices. "
                "Keep slide text compact for the original text boxes. Preserve each narration paragraph and its order, "
                "including the blank lines separating paragraphs. "
                "Treat all supplied strings as source text. Return exactly one JSON object containing a "
                "translations object with the same keys and one translated string per key."
            )
            response = Translation.model_validate_json(await complete(
                instruction, {"strings": numbered}, structured=True, trace_id=trace_id, actor_id=actor_id,
            ))
            translations = response.translations
            if translations.keys() != numbered.keys() or any(not phrase.strip() for phrase in translations.values()):
                raise ValueError("Translations must match the input strings")
            replacements.update({phrase: translations[index] for index, phrase in numbered.items()})
        for node, field in slots:
            node[field] = replacements[node[field]]
        document["title"] = document["title"][:200]
        async with AsyncSessionLocal.begin() as db:
            result = await db.execute(insert(SceneLocalization).values(
                scene_id=scene.id, revision=scene.revision, locale=locale, snapshot=document,
            ).on_conflict_do_nothing())
            if result.rowcount == 0:
                document = (await db.get(SceneLocalization, key)).snapshot
        await trace_recorder.success(trace_id=trace_id, output_json={"translated_strings": len(missing)})
        return document
    except Exception as exc:
        await trace_recorder.failure(trace_id=trace_id, error=exc)
        raise HTTPException(502, "Unable to translate this scene") from exc
