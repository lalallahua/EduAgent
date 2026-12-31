import json
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pptx import Presentation
from pydantic import ValidationError

from services.export_service.app.ppt.document import lesson_deck
from services.export_service.app.ppt.teaching import render_course_ppt
from services.generation_service.app import graph, narration
from services.generation_service.app.graph import OutlineRequest, build_document
from services.generation_service.app.skill_prompts import (
    PAPER_PPT_SKILL,
    PPT_NARRATION_SKILL,
    PPT_SKILL,
)


@pytest.fixture
def draft():
    manuscript = "benchmark.pdf"
    return {
        "request": {"topic": "Latency under repeated requests", "ppt_mode": "paper", "locale": "en"},
        "metadata": {
            "course_id": str(uuid4()), "version_id": str(uuid4()), "title": "Benchmark study",
            "version_no": 1, "state": "draft",
        },
        "outline": {"chapters": [{"title": "Measurement", "objective": "Interpret latency."}]},
        "evidence": [
            {"index": index, "evidence_id": str(uuid4()), "source_filename": manuscript, "page_no": index}
            for index in (1, 2)
        ],
    }


def slide(title, index):
    return {
        "title": title,
        "evidence": [index],
        "sections": [{"heading": key, "body": text} for key, text in (
            ("Measure", "Read the recorded median latency."),
            ("Conditions", "Both cases used the same inputs."),
            ("Scope", "Only one workload was evaluated."),
        )],
    }


def test_paper_requires_selected_material():
    assert OutlineRequest(topic="Benchmark").ppt_mode == "course"
    with pytest.raises(ValidationError, match="Select at least one processed paper material"):
        OutlineRequest(topic="Benchmark", ppt_mode="paper")


def test_paper_ppt_keeps_page_sources_and_notes(draft):
    raw = {"lessons": [{"slides": [slide("Baseline", 1), slide("Result", 2)]}]}
    document = build_document({**draft, "raw": json.dumps(raw)}).model_dump(mode="json")
    assert [item["type"] for item in document["scenes"]] == ["slide", "slide"]
    document["scenes"][1]["payload"]["narration"] = "Read the median.\n\nCompare the same workload."
    deck = lesson_deck({**document, "export_locale": "en"})
    pptx, html = render_course_ppt(deck)
    presentation = Presentation(BytesIO(pptx))
    assert deck.skill == PAPER_PPT_SKILL
    assert deck.pages[0].title == "Latency under repeated requests"
    assert deck.pages[1].sources == ["benchmark.pdf · p. 1"]
    assert deck.pages[2].sources == ["benchmark.pdf · p. 2"]
    assert presentation.slides[2].notes_slide.notes_text_frame.text == (
        "Read the median.\n\nCompare the same workload.\n\nbenchmark.pdf · p. 2"
    )
    assert "benchmark.pdf · p. 2" in html.decode()
    assert PAPER_PPT_SKILL in presentation.core_properties.keywords
    assert "Renderer: python-pptx" in presentation.core_properties.keywords
    title = next(shape for shape in presentation.slides[2].shapes if shape.has_text_frame and shape.text == "Result")
    title.text = "Edited result"
    edited = BytesIO()
    presentation.save(edited)
    assert "Edited result" in [shape.text for shape in Presentation(edited).slides[2].shapes if shape.has_text_frame]
    assert b'viewBox="0 0 1280 720"' in html


def test_paper_ppt_rejects_unsupplied_excerpt(draft):
    raw = {"lessons": [{"slides": [slide("Result", 9)]}]}
    with pytest.raises(ValueError, match="excerpt numbers"):
        build_document({**draft, "raw": json.dumps(raw)})


@pytest.mark.asyncio
async def test_paper_lecture_reads_only_the_narration_skill(monkeypatch):
    loaded = []

    def load(skill):
        loaded.append(skill)
        return "Explain the visible slide."

    async def complete(*args, **kwargs):
        return json.dumps({"slides": [{"scene_id": "slide-1", "paragraphs": ["Read the result."]}]})

    monkeypatch.setattr(narration, "read_skill", load)
    monkeypatch.setattr(narration, "complete", complete)
    scene = {"id": "slide-1", "title": "Result", "payload": {"elements": [{"text": "Measured latency", "paragraph": 0}]}}
    await narration.narrate_chapter(
        [scene], chapter="Results", objective="Read a result", language="English",
        evidence=[], trace_id=None, actor_id=None, mode="paper",
    )
    assert loaded == [PPT_NARRATION_SKILL]
    assert scene["payload"]["narration"] == "Read the result."


def test_historical_course_still_uses_course_skill(draft):
    draft["request"].pop("ppt_mode")
    raw = {"lessons": [{
        "slides": [slide("Concept", 1), slide("Example", 2)],
        "question": "What was evaluated?", "options": ["Latency", "Speed", "Energy"],
        "correct_option": 0, "explanation": "The reported metric is latency.",
    }]}
    document = build_document({**draft, "raw": json.dumps(raw)}).model_dump(mode="json")
    document["course_metadata"].pop("ppt_mode")
    assert lesson_deck(document).skill == PPT_SKILL
    assert [item["type"] for item in document["scenes"]] == ["slide", "slide", "quiz"]

@pytest.mark.parametrize("mode,phase,expected", [
    ("course", "outline", ["composition"]),
    ("course", "draft", [PPT_SKILL,"composition","visual","reasoning"]),
    ("paper", "outline", [PAPER_PPT_SKILL,"composition"]),
    ("paper", "draft", [PAPER_PPT_SKILL,"composition","visual","reasoning","evidence"]),
])
async def test_generation_records_only_loaded_guides(monkeypatch, draft, mode, phase, expected):
    event = AsyncMock()
    model = AsyncMock(return_value="{}")
    monkeypatch.setattr(graph.trace_recorder, "event", event)
    monkeypatch.setattr(graph, "providers", lambda task: [SimpleNamespace(model="test")])
    monkeypatch.setattr(graph, "complete", model)
    draft["request"]["ppt_mode"] = mode
    await graph.generate({**draft, "phase": phase, "trace_id": uuid4(), "owner_id": uuid4()})
    recorded = event.await_args_list[0].kwargs["payload_json"]
    assert recorded["skills"] == [name if name in {PPT_SKILL,PAPER_PPT_SKILL} else
                                  f"eduagent-ppt/references/{name}.md" for name in expected]
    assert model.await_args.kwargs["task"] == ("paper" if mode=="paper" else "slides" if phase=="draft" else "outline")
    prompt = model.await_args.args[0]
    for name in (PPT_SKILL, PAPER_PPT_SKILL):
        assert (graph.read_skill(name) in prompt) == (name in expected)


def test_each_design_preserves_text_and_paragraph_anchors():
    from services.generation_service.app.layouts import compose_slide, PALETTES
    from typing import get_args
    for design in PALETTES:
        for layout in get_args(graph.GeneratedSlide.model_fields["layout"].annotation):
            for n in (1,2,3,4,5):
                example=graph.GeneratedSlide(layout=layout,title="颜色 · Color",
                    sections=[dict(heading=f"Tone {i}",body=f"灰度值 = {i}",value=i,unit="px") for i in range(n)])
                boxes,bg=compose_slide(example,{"design":design})
                assert bg=="#FFFFFF"
                assert [b["paragraph"] for b in boxes if "paragraph" in b]==list(range(n))
                assert all(b["width"]>0 and b["height"]>0 and b["x"]+b["width"]<=960 and b["y"]+b["height"]<=540 for b in boxes)


def test_white_deck_native_data_objects():
    from services.generation_service.app.layouts import compose_slide
    from services.export_service.app.ppt.document import Deck, Page
    from zipfile import ZipFile
    theme = dict(ink="#FFFFFF", accent="#FFFCCC", background="#111122", font="Calibri")
    pages = [Page("Pixel values","cover"), Page("Sampling","section")]
    for kind in ("diagram","chart"):
        example = graph.GeneratedSlide(layout=kind, title="Pixel values",
            matrix=[[100,200],[50,150]] if kind=="diagram" else None,
            sections=[dict(heading=label, body="Sample", value=value, unit="px")
                      for label,value in [("Nearest",100),("Bilinear",125)]])
        items, bg = compose_slide(example, {"design":"tech","ppt_theme":theme})
        assert bg == "#FFFFFF" and items[0]["color"] != bg
        pages.append(Page(example.title,"slide",canvas=items,background=bg,notes="Same sample"))
    binary, html = render_course_ppt(Deck("Pixel values","",False,pages,theme=theme))
    presentation = Presentation(BytesIO(binary))
    assert all(str(page.background.fill.fore_color.rgb)=="FFFFFF" for page in presentation.slides)
    assert html.count(b'style="background:#FFFFFF"') == len(pages)
    table = next(s.table for s in presentation.slides[2].shapes if s.has_table)
    assert [cell.text for cell in table.iter_cells()] == ["100","200","50","150"]
    chart = next(s.chart for s in presentation.slides[3].shapes if s.has_chart)
    assert list(chart.series[0].values) == [100,125]
    assert any(name.endswith(".xlsx") for name in ZipFile(BytesIO(binary)).namelist())


def test_legacy_trace_hides_profile_and_tool_data():
    from services.harness_runtime.app.admin import trace_view
    detail = {"recall": [{"id":"key"}],"events":[{"input":{"learner_memory":[{"note":"private"}]}},
              {"memory":[{"source":"scene"}],"steps":[{"tool":"learning.history","result":"private"}]}],
              "spans":[{"output":{"result":{"memories":[{"note":"private"}]}}}],"recall_count":1}
    result = trace_view(detail)
    assert result["recall_count"]==1 and result["events"][1]["steps"]==[{"tool":"learning.history"}]
    assert all(v not in json.dumps(result) for v in ("private","scene","key"))
