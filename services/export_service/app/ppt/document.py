from base64 import b64decode
from dataclasses import dataclass, field
from textwrap import wrap

from services.export_service.app.formats import elements, lines
from services.generation_service.app.skill_prompts import PAPER_PPT_SKILL, PPT_SKILL, ppt_skill

SKILLS = {PPT_SKILL: "EduAgent PPT", PAPER_PPT_SKILL: "Paper presentation"}
LEGACY_SKILLS = {
    "scientific-slides": "Scientific Slides",
    "presentation-skill": "presentation-skill",
    "ppt-master": "PPT Master",
    "slidesage": "SlideSage",
}


@dataclass
class Page:
    title: str
    kind: str
    chapter: str = ""
    body: list[str] = field(default_factory=list)
    notes: str = ""
    sources: list[str] = field(default_factory=list)
    image: bytes | None = None
    canvas: list[dict] | None = None
    background: str | None = None


@dataclass
class Deck:
    title: str
    description: str
    zh: bool
    pages: list[Page]
    skill: str = PPT_SKILL
    theme: dict | None = None

    def label(self, zh, en):
        return zh if self.zh else en


def lesson_deck(doc, *, legacy=False):
    course = doc["course_metadata"]
    mode = course.get("ppt_mode", "course")
    title = (course.get("ppt_title") or course["title"]) if mode == "paper" else course["title"]
    description = (course.get("description") or "") if mode == "course" else ""
    zh = doc.get("export_locale", "zh-CN") == "zh-CN"
    deck = Deck(title, description, zh, [Page(title, "cover")], ppt_skill(mode), course.get("ppt_theme"))
    chapters = {item["id"]: item["title"] for item in doc["curriculum"]["chapters"]}
    concepts = {item["id"]: item for item in doc["curriculum"]["concepts"]}
    evidence = {item["evidence_id"]: item for item in doc["evidence_manifest"]}
    previous = None
    for scene in doc["scenes"]:
        kind = scene["type"]
        chapter_id = scene["chapter_id"]
        chapter = chapters[chapter_id]
        if chapter_id != previous and len(chapters) > 1:
            deck.pages.append(Page(chapter, "section"))
        previous = chapter_id
        name = scene["title"]
        payload = scene["payload"]
        images = []
        body = lines(scene)
        notes = ""
        if kind == "slide":
            fragments = list(dict.fromkeys(str(item.get("text") or "").strip() for item in payload["elements"]))
            body = [value for value in fragments if value and value != name]
            images = [
                b64decode(source.split(",", 1)[1])
                for item in payload["elements"]
                if item.get("type") == "image"
                and (source := str(item.get("src") or "")).startswith("data:image/")
                and ";base64," in source
            ] if legacy else []
            notes = "" if payload.get("narration_stale") else payload["narration"] or ""
        elif kind == "interactive":
            body = [deck.label("此活动可在 EduAgent 课堂中操作。", "Open this activity in the EduAgent classroom.")]
        source_labels = []
        if kind == "slide":
            related = payload.get("evidence_ids")
            if related is None:
                related = concepts.get(chapter_id, {}).get("evidence_ids", [])
            for key in (key for key in related if key in evidence):
                item = evidence[key]
                section = item.get("source_filename") or item.get("section") or deck.label("课程资料", "Course source")
                if (number := item.get("page_no")) is not None:
                    section += " · " + deck.label(f"第 {number} 页", f"p. {number}")
                elif item.get("source_filename") and item.get("section"):
                    section += " · " + item["section"]
                source_labels.append(section)
            if not legacy:
                deck.pages.append(Page(name, kind, chapter, notes=notes, sources=source_labels, canvas=elements(scene),
                                       background=payload.get("canvas_background")))
                continue
        blocks = [
            part
            for entry in body
            for line in entry.splitlines()
            for part in wrap(line, width=94, break_on_hyphens=False)
        ]
        page_size = 5 if kind == "quiz" and not legacy else 4
        groups = [blocks[start:start + page_size] for start in range(0, len(blocks), page_size)]
        if not groups and not images:
            groups.append(())
        for index, group in enumerate(groups):
            heading = name if index == 0 else name + deck.label("（续）", " (continued)")
            deck.pages.append(Page(heading, kind, chapter, list(group), notes if index == 0 else "", source_labels))
        for index, image in enumerate(images, 1):
            heading = name + " · " + deck.label(f"图 {index}", f"Figure {index}")
            deck.pages.append(Page(heading, "figure", chapter, notes=notes if not groups and index == 1 else "",
                                   sources=source_labels, image=image))
    return deck


