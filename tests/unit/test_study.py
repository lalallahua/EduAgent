import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from services.generation_service.app.models import LearningJob
from services.agent_service.app import planner
from services.agent_service.app.main import view
from services.generation_service.app.graph import StudentOutline
from services.generation_service.app.tasks import queue_key
from services.knowledge_service.app.services.search_service import rank, terms
from services.learner_service.app.study import present


def test_checkpoint_key_separates_restarted_chapter():
    job = LearningJob(id=uuid4(), done=0, epoch=0)
    keys = [queue_key(job)]
    job.outline = {"chapters": [{}, {}]}
    keys.append(queue_key(job))
    job.done = 1
    keys.append(queue_key(job))
    job.epoch += 1
    assert len({*keys, queue_key(job)}) == 4


def test_dependencies_are_acyclic():
    draft = {"title": "Course", "description": "Test", "chapters": [
        {"title": "Bits", "objective": "Count bits"},
        {"title": "Depth", "objective": "Represent colours", "prerequisites": [1]},
    ]}
    assert StudentOutline.model_validate(draft).chapters[1].prerequisites == [1]
    draft["chapters"][0]["prerequisites"] = [2]
    with pytest.raises(ValidationError):
        StudentOutline.model_validate(draft)


def test_lexical_recall_preserves_chinese_and_technical_names():
    rows = [{"text": "green bits", "distance": .15, "similarity": .85},
            {"text": "RGB565 颜色编码", "distance": .21, "similarity": .79}]
    assert terms("RGB565 位深") == ["rgb565", "位深"]
    assert rank("RGB565", rows, "vector")[0] == rows[0]
    assert rank("RGB565", rows)[0] == rows[1]


def test_new_card_does_not_expose_solution_until_submission():
    card = SimpleNamespace(id=uuid4(), choice=None, correct=None,
                           content={"question": "q", "options": ["a", "b", "c"], "diagnosis": "d",
                                    "correction": "c", "correct_option": 1, "explanation": "reason"})
    assert "correct_option" not in present(card) and "explanation" not in present(card)
    card.choice = 0
    card.correct = False
    assert present(card)["correct_option"] == 1


async def test_planner_uses_returned_evidence_in_next_step(monkeypatch):
    outputs = [[{"name": "knowledge__search_course", "arguments": json.dumps({"query": "RGB"})}],
               [{"name": "knowledge__get_source", "arguments": json.dumps({"evidence_id": "A"})}],
               [{"name": "finish", "arguments": "{}"}]]
    generate = AsyncMock(side_effect=outputs)
    execute = AsyncMock(side_effect=[{"evidence": [{"evidence_id": "A", "text": "matched"}]},
                                     {"evidence_id": "A", "text": "original"}])
    monkeypatch.setattr(planner, "complete", generate)
    monkeypatch.setattr(planner, "call_tool", execute)
    state = {"event": {"text": "Compare sources", "kind": "ask"}, "has_materials": True,
             "evidence": [], "concept": {"title": "RGB"}, "student_id": "owner", "course_id": "course"}
    resources = await planner.plan(state, {"title": "page"})
    assert resources["evidence"][0]["text"] == "original"
    assert generate.call_args_list[1].args[1]["sources"][0]["id"] == "A"
    assert execute.call_args.kwargs["owner_id"] == "owner"
    assert all("github" not in str(c.kwargs) for c in generate.call_args_list)


def test_incomplete_course_snapshot_keeps_active_slide():
    session = SimpleNamespace(id=uuid4(), course_version_id=uuid4(), status="active",
                              scene_index=0, state={}, player_state={}, teacher_style="guided", next_seq=1)
    page = {"id": "1", "title": "Bits", "type": "slide"}
    doc = {"scenes": [page], "pending": True, "course_metadata": {"title": "RGB"}}
    assert view(session, doc)["pending"]
    doc.update(pending=False, scenes=[page, {**page, "id": "2"}])
    response = view(session, doc)
    assert response["scene"] == page and response["scene_count"] == 2 and not response["pending"]


def test_self_study_level_uses_relevant_recent_progress_only():
    from services.generation_service.app.self_study import recommend_level
    progress = dict(kind="progress", similarity=.9, mastery=.82, mistakes=[], attempts=4)
    assert recommend_level([])=="beginner"
    assert recommend_level([dict(progress, similarity=.44)])=="beginner"
    assert recommend_level([dict(progress, mistakes=["wrong order"])])=="intermediate"
    assert recommend_level([progress])=="advanced"


def test_optional_reflection_only_on_last_slide_in_a_chapter():
    session = SimpleNamespace(id=uuid4(), course_version_id=uuid4(), status="active",
                              scene_index=0, state={}, player_state={},teacher_style="examples",next_seq=1)
    slide = dict(id="a",chapter_id="first",title="Stack",type="slide")
    discussion = dict(id="d",chapter_id="first",title="Exercise",type="discussion",payload={"topic":"Which item is removed?"})
    document = dict(course_metadata={"title":"Order"},interactive=True,language="en",
                    scenes=[slide,dict(slide,id="b"),discussion,dict(slide,id="c",chapter_id="second")])
    assert view(session,document)["reflection"] is None
    session.scene_index=1
    assert view(session,document)["reflection"]==discussion["payload"]["topic"]
    document["interactive"]=False
    assert view(session,document)["reflection"] is None
    assert view(session,document)["language"]=="en"
