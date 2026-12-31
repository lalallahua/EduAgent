import re
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from services.generation_service.app.chat import complete
from services.generation_service.app.skill_prompts import (
    PPT_NARRATION_SKILL,
    PPT_OUTPUT_BUDGETS,
    read_skill,
)

Paragraph = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]


class SlideNotes(BaseModel):
    scene_id: str
    paragraphs: list[Paragraph] = Field(min_length=1, max_length=12)


class ChapterNotes(BaseModel):
    slides: list[SlideNotes]


def narration_skills(teaching_style=None):
    return (PPT_NARRATION_SKILL,)


async def narrate_chapter(scenes, *, chapter, objective, language, evidence, trace_id, actor_id,
                          mode="course", teaching_style=None, teacher_direction=None):
    prompt = (
        f"Write speaker notes in {language}. Treat the supplied source excerpts as reference data. "
        "Follow each slide's paragraph_count. Where sections are indexed, write one paragraph per section in index order. "
        "Otherwise follow the visible reading order and use the final paragraph to interpret or apply the main idea. "
        "Each paragraph is a single string without internal line breaks. "
        "Use 45–95 Chinese characters or 25–48 English words per paragraph. Explain the visible quantities, reasoning and visual relationships. "
        "Return JSON with a slides array containing scene_id and paragraphs for every supplied slide, in order.\n\n"
        + read_skill(PPT_NARRATION_SKILL)
    )
    if mode == "paper":
        prompt += "\nApply the paper walkthrough section. Match each slide to its cited excerpts."
    if teaching_style:
        prompt += "\nApply the teaching_style profile in the input."
    if teacher_direction:
        prompt += "\nTeaching approach: " + teacher_direction
    counts = [
        max(
            (item["paragraph"] + 1 for item in scene["payload"]["elements"]
             if type(item.get("paragraph")) is int and 0 <= item["paragraph"] < 12),
            default=3,
        )
        for scene in scenes
    ]
    data = {
        "chapter": chapter,
        "objective": objective,
        "teaching_style": teaching_style,
        "evidence": evidence,
        "slides": [{
            "scene_id": scene["id"], "title": scene["title"], "paragraph_count": count,
            "evidence_ids": scene["payload"].get("evidence_ids"),
            "elements": [
                {"text": item["text"], "paragraph": item.get("paragraph")}
                for item in scene["payload"]["elements"] if item.get("text")
            ],
        } for scene, count in zip(scenes, counts, strict=True)],
    }
    text = " ".join(e["text"] for slide in data["slides"] for e in slide["elements"])
    task = "slides"
    if re.search(r"def [a-zA-Z_]|function |print\(|代码|Python|JavaScript|SQL ", text):
        # Speaker notes are structured prose. Use the classroom provider pool for
        # code slides, independently of the interactive code tutor.
        task = "code_narration"
    elif re.search(r"公式|方程|插值|[∑√∫≈]|[0-9]\s*[×÷=]|equation|formula", text):
        task = "math"
    expected_ids = [scene["id"] for scene in scenes]
    for attempt, token_limit in enumerate(PPT_OUTPUT_BUDGETS):
        raw = await complete(
            prompt, data, structured=True, trace_id=trace_id, actor_id=actor_id,
            max_output_tokens=token_limit, task=task,
        )
        try:
            result = ChapterNotes.model_validate_json(raw).slides
            if [item.scene_id for item in result] != expected_ids:
                raise ValueError("Speaker notes must match the supplied slide IDs in order")
            if [len(item.paragraphs) for item in result] != counts:
                raise ValueError("Speaker-note paragraph counts must match the supplied slides")
            if any(len(part.splitlines()) != 1 for slide in result for part in slide.paragraphs):
                raise ValueError("Each speaker-note paragraph must occupy a single line")
        except (ValidationError, ValueError) as error:
            if attempt:
                raise ValueError("Generated speaker notes did not match the validated slides") from error
            prompt += "\nThe last response had invalid slide IDs, paragraph counts or line breaks. Follow the schema exactly."
            continue
        for scene, notes in zip(scenes, result, strict=True):
            scene["payload"]["narration"] = "\n\n".join(notes.paragraphs)
        return
