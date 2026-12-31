from io import BytesIO
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Pt

from services.agent_service.app import graph as classroom
from services.agent_service.app.classroom import teaching_context, teaching_skills, citations
from services.export_service.app.ppt.document import Deck, Page
from services.export_service.app.ppt.teaching import render_course_ppt
from services.generation_service.app.graph import DraftRequest, Outline, SlideSection, validate
from services.generation_service.app.ppt_import import (
    TemplateLayout,
    fit_template,
    read_pptx,
    template_layout,
)


def presentation():
    ppt = Presentation()
    ppt.slide_width, ppt.slide_height = Pt(960), Pt(540)
    page = ppt.slides.add_slide(ppt.slide_layouts[6])
    page.background.fill.solid()
    page.background.fill.fore_color.rgb = RGBColor.from_string("F4F1EC")
    for text, (x, y, width, height) in (
        ("Lab template", (72, 48, 810, 88)),
        ("First source box", (88, 150, 235, 210)),
        ("Second source box", (365, 150, 235, 210)),
        ("Third source box", (647, 150, 235, 210)),
    ):
        box = page.shapes.add_textbox(Pt(x), Pt(y), Pt(width), Pt(height))
        box.text_frame.text = text
        box.text_frame.paragraphs[0].font.color.rgb = RGBColor.from_string("102B42")
    picture = BytesIO()
    Image.new("RGB", (20, 18), "navy").save(picture, "PNG")
    picture.seek(0)
    page.shapes.add_picture(picture, Pt(800), Pt(15), Pt(55), Pt(32))
    page.notes_slide.notes_text_frame.text = "Original lecture notes."
    stream = BytesIO()
    ppt.save(stream)
    return stream.getvalue()


def test_import_clone_layout_and_export_keep_editable_content():
    [page] = read_pptx(presentation())
    assert page.background == "#F4F1EC"
    assert page.elements[1]["x"] == 88
    assert page.elements[1]["color"] == "#102B42"
    assert not page.warnings
    assert page.narration == "Original lecture notes."
    [layout] = template_layout([page])
    layout = TemplateLayout.model_validate(layout).model_dump(exclude_none=True)
    sections = [SlideSection(heading=f"Heading {i}", body=f"New content {i}") for i in range(3)]
    elements = fit_template(layout, "New lesson", sections)
    assert [item["x"] for item in elements[1:]] == [72, 88, 365, 647]
    deck = Deck("New lesson", "", False, [Page(
        "New lesson", "slide", notes="New notes", canvas=elements, background=page.background,
    )])
    binary, html = render_course_ppt(deck)
    [slide] = Presentation(BytesIO(binary)).slides
    assert "New notes" in slide.notes_slide.notes_text_frame.text
    assert 'class="slide"' in html.decode() and "background:#FFFFFF" in html.decode()
    assert str(slide.background.fill.fore_color.rgb) == "FFFFFF"
    text = [shape.text for shape in slide.shapes if shape.has_text_frame]
    assert "New lesson" in text and not any("source box" in line for line in text)
    assert any(shape.shape_type.name == "PICTURE" for shape in slide.shapes)


def test_classroom_explanation_skill_receives_current_page_and_requested_board():
    state = {
        "scene": {"type": "slide", "id": "second-slide", "order_no": 2, "title": "The current page",
                  "payload": {"elements": [{"id": "diagram", "type": "text", "text": "Signal enters here."}]}},
        "event": {"kind": "ask", "locale": "en", "text": "Why this direction?", "reference": "diagram",
                  "prefer_board": True},
        "agent": {"instruction": "Use a short example."},
        "resources": {"evidence": [{"evidence_id": "source", "text": "Source excerpt"}]},
        "decision": {"learning_goal": "Understand the path"},
        "prior_messages": [],
    }
    data = teaching_context(state)
    assert data["selection"] == "Signal enters here."
    assert data["evidence"][0]["text"] == "Source excerpt"
    assert "visual-explanation" in teaching_skills(state)
    assert not citations("[5]", state)
    assert citations("Fact [1]", state) == state["resources"]["evidence"]


async def test_board_layout_uses_selected_speaker_and_current_example(monkeypatch):
    model = AsyncMock(return_value='{"message":"Use the midpoint [1]", "steps":["mid = 1", "A[1] = 3"]}')
    monkeypatch.setattr(classroom, "complete", model)
    state = {
        "scene": {"type": "slide", "id": "slide", "title": "Find 3", "order_no": 1,
                  "payload": {"elements": [{"text": "A = [1,3,5]"}]}},
        "event": {"kind": "ask", "prefer_board": True, "text": "Show me", "locale": "en"},
        "agent": {"role": "ta", "speaker_id": "assistant", "instruction": "Explain."},
        "resources": {"evidence": [{"text": "Source"}]}, "prior_messages": [],
        "decision": {"action": "explain", "learning_goal": "Search"},
    }
    action = (await classroom.execute(state))["action"]
    assert model.await_count == 1 and model.call_args.args[1]["slide"] == ["A = [1,3,5]"]
    assert action["persona"] == "AI Teaching Assistant" and action["evidence"] == [{"text": "Source"}]
    clear, first, second = action["whiteboard"]
    assert clear["kind"] == "clear" and first["y"] + first["height"] < second["y"]
    model.return_value = '{"steps":["mid = 1","Found: A[1] = 3"]}'
    board_only = (await classroom.execute(state))["action"]
    assert board_only["message"] == "" and len(board_only["whiteboard"]) == 3


async def test_native_debate_turns_use_separate_notes_and_shared_argument(monkeypatch):
    from services.agent_service.app import classroom as native
    model = AsyncMock(side_effect=["Compare both ends [1].", "What if both ends match?"])
    monkeypatch.setattr(native, "complete", model)
    state = {
        "scene": {"type": "discussion", "title": "Bounds", "id": "s", "payload": {}},
        "event": {"kind": "debate", "locale": "en", "text": "Which side?"},
        "agent": {"role": "classmate", "instruction": "Explain."},
        "resources": {"evidence": [{"text": "Compare the endpoints."}]},
        "decision": {"action": "debate"}, "prior_messages": [],
        "role_notes": {"analysis": ["left"], "challenge": ["right"]},
    }
    action = (await classroom.execute(state))["action"]
    first, second = [call.args[1] for call in model.await_args_list]
    assert first["own_notes"] == ["left"] and second["own_notes"] == ["right"]
    assert second["peer"] == action["message"]
    assert action["peers"][0]["speaker_id"] == "challenge"
    assert action["evidence"] == state["resources"]["evidence"] and not action["peers"][0]["evidence"]
    assert not action["handoff"]["closed"]


def test_selected_skill_files_are_bundled():
    from services.generation_service.app.skill_prompts import SKILLS_DIR, read_skill, design_guides
    for path in SKILLS_DIR.glob("*/SKILL.md"):
        assert read_skill(path.parent.name)
    ids, body = design_guides({"ppt_mode":"paper","ppt_theme":{"accent":"#000000"}}, "draft")
    assert len(ids) == 5 and all((SKILLS_DIR / resource).read_text("utf-8") in body for resource in ids)


def test_progress_advances_only_when_tests_pass():
    from services.learner_service.app.milestones import progress, RGB_STAGES
    plan = progress(RGB_STAGES)["state"]
    build = progress(RGB_STAGES, plan, True)["state"]
    assert progress(RGB_STAGES, build, False)["state"] == build
    assert progress(RGB_STAGES, build, True)["state"]["status"] == "completed"


def test_audio_header_duration():
    from services.media_service.app.main import pcm_wav, wav_seconds
    assert wav_seconds(pcm_wav(bytes(96000), 24000)[:4096]) == 2


async def test_outline_ignores_unrequested_model_teaching_style(monkeypatch):
    outline = Outline.model_validate({
        "chapters": [{"title": "Binary search", "objective": "Identify the next range"}],
        "teaching_style": {
            "introduction": "Begin with an example", "examples": "Compare the two halves",
            "pacing": "Explain each step", "transitions": "Summarize before continuing",
        },
    })
    monkeypatch.setattr("services.generation_service.app.graph.trace_recorder.event", AsyncMock())
    result = await validate({
        "phase": "outline", "request": {"topic": "Binary search"}, "raw": outline.model_dump_json(),
        "attempt": 1, "trace_id": uuid4(),
    })
    assert result["errors"] == []
    assert "teaching_style" not in result["outline"]
    draft = DraftRequest.model_validate({"request": {"topic": "Binary search"}, "outline": outline.model_dump()})
    assert draft.outline.teaching_style is None

@pytest.mark.parametrize("kind,text,policy,speaker,reason", [
    ("ask", "老师和助教有什么区别？", "adaptive", "teacher", "slide_explanation"),
    ("ask", "请助教举个例子", "adaptive", "assistant", "learner_request"),
    ("ask", "Can the TA give me an example?", "adaptive", "assistant", "learner_request"),
    ("ask", "给个提示", "adaptive", "assistant", "remediation"),
    ("explain", "请分析型同学讲一讲", "adaptive", "analysis", "learner_request"),
    ("whiteboard", "质疑型同学，请画反例", "adaptive", "challenge", "learner_request"),
    ("ask", "请同学提出一个反例", "adaptive", "challenge", "learner_request"),
    ("ask", "Can a classmate give a counterexample?", "adaptive", "challenge", "learner_request"),
    ("ask", "请助教给个提示", "teacher_only", "teacher", "teacher_only"),
    ("ask", "Why?", "reviewed_router", "analysis", "reviewed_router"),
    ("ask", "@teacher, why?", "reviewed_router", "teacher", "learner_request"),
])
def test_slide_routing_reaches_runtime(monkeypatch, kind, text, policy, speaker, reason):
    from types import SimpleNamespace
    monkeypatch.setattr(classroom, "providers", lambda: [SimpleNamespace(model="test")])
    state = {
        "scene": {"type": "slide", "id": "rgb", "order_no": 1, "title": "RGB", "payload": {"elements": []}},
        "event": {"kind": kind, "text": text}, "mastery": {"attempts": 0, "mastery": 0},
        "policy": policy, "concept": {"title": "RGB"}, "has_materials": False,
        "evidence": [], "resources": {"evidence": []}, "prior_messages": [],
    }
    if policy == "reviewed_router":
        state["router_rules"] = {"ask:new": {"action": "question", "role": "classmate"}}
    state.update(classroom.decide(state))
    state.update(classroom.route(state))
    assert state["agent"]["route_reason"] == reason
    assert state["agent"]["speaker_id"] == speaker
    assert "classroom-explanation" in teaching_skills(state)
    if kind == "whiteboard":
        assert "visual-explanation" in teaching_skills(state)


async def test_slide_source_uses_exact_reference_or_course_search(monkeypatch):
    tool = AsyncMock(side_effect=[{}, {"text": "original"}, {}, {"evidence": []}])
    monkeypatch.setattr(classroom, "call_tool", tool)
    state = {
        "scene": {"payload": {"evidence_ids": ["ref"]}}, "has_materials": True,
        "event": {"kind": "ask", "text": "出处？"}, "decision": {"action": "question", "intent": "source"},
        "course_id": "course", "student_id": "viewer", "evidence": [{"evidence_id": "ref", "material_id": "doc"}],
    }
    result = await classroom.collect_tools(state)
    assert result["resources"]["evidence"][0]["text"] == "original"
    tool.assert_awaited_with("knowledge.get_source", {"evidence_id": "ref"},
                             role="student", course_id="course", owner_id="viewer")
    state["scene"]["payload"]["evidence_ids"] = []
    await classroom.collect_tools(state)
    tool.assert_awaited_with("knowledge.search_course", {"query": "出处？"},
                             role="student", course_id="course", owner_id="viewer")
