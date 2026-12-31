from unittest.mock import AsyncMock
import pytest

from services.agent_service.app import delegation as loop
from services.agent_service.app.initiatives import intervention,destinations


def test_single_checkpoint_and_permitted_destinations():
    def scene(kind,chapter=1,**payload):
        return {"type":kind,"title":kind,"chapter_id":chapter,"payload":payload}
    doc={"scenes":[scene("slide"),scene("slide",actions=[dict(kind="raise_hand",topic="Compare")]),
                   scene("quiz",feedback_policy={"learning_phase":"transfer"}),scene("interactive"),
                   scene("quiz"),scene("slide",2)]}
    assert intervention(doc,0,{}) is None
    assert intervention(doc,1,{})["topic"]=="Compare"
    targets=destinations(doc,1)
    assert targets["quiz"]["index"]==4 and targets["experiment"]["index"]==3
    assert "next_slide" not in targets and not destinations(doc,2)


@pytest.mark.parametrize("raw,expected", [
    ('{"next":"move","target":"another_course"}',"stop"),
    ('{"next":"call_agent","agent":"teacher","task":"repeat"}',"stop"),
    ('{"next":"call_agent","agent":"challenge","task":"find the edge case"}',"call_agent"),
    ('{"next":"move","target":"quiz"}',"move"),
    ('{"next":"board","task":"draw"}',"board"),
    ('{"next":"cue"}',"cue"),
    ('{"next":"seek","step":-1}',"stop"),
    ('{}',"stop")])
async def test_decision_boundaries(monkeypatch,raw,expected):
    model = AsyncMock(return_value=raw)
    monkeypatch.setattr(loop.director,"complete",model)
    state=dict(action={"tool":"teacher","message":"Hi","peers":[]},event={"kind":"ask"},
               destinations={"quiz":{"title":"Check"}}, decision={"learning_goal":"x","signal":"y"},
               scene={"type":"slide","payload":{},"title":"lesson"},mastery={})
    plan=await loop.rethink(state)
    assert plan["plan"]["next"]==expected
    state["action"]["peers"]=[dict(tool="analysis",message="x")]*4
    assert (await loop.rethink(state))["plan"]["reason"]=="budget"
    model.assert_awaited_once()


def test_checked_signal_and_draft():
    quiz={"scenes":[dict(type="quiz",title="Q")]}
    progress=dict(miss_streak=2,quiz={"state":{"phase":"draft"}})
    assert not intervention(quiz,0,progress)
    progress["quiz"]["state"]["phase"]="reviewed"
    assert intervention(quiz,0,progress)["trigger"]=="mistake"
    progress["miss_streak"]=0
    assert not intervention(quiz,0,progress)


def lesson_fixture():
    import json
    from uuid import uuid4
    def check(q):
        return dict(question=q,options=["1","2","3"],correct_option=1,explanation="Two terms.")
    lesson=dict(**check("How many elements in [3,5]?"),retest=check("Count [7,4]"),
                transfer=check("How many rows in a pair?"),discussion_topic="Can two numbers sum to zero?",
                practice=dict(title="Count",goal="Count pairs",instructions="Make a pair",criteria=["size","sum"]),
                slides=[dict(title="Array sum",layout="comparison",
                       sections=[dict(heading="Count",body="Use length"),dict(heading="Add",body="Use an accumulator")])])
    return dict(request=dict(topic="Array sum",locale="en",interactive=True),personal=True,evidence=[],
                metadata=dict(course_id=str(uuid4()),version_id=str(uuid4()),title="Study",version_no=1,state="draft"),
                outline={"chapters":[{"title":"Array sum","objective":"Understand count and sum"}]},
                raw=json.dumps({"lessons":[lesson]}))


def test_generated_course_has_checkpoint_and_safe_destinations():
    from services.generation_service.app.graph import build_document
    doc=build_document(lesson_fixture()).model_dump(mode="json")
    assert intervention(doc,0,{})["initiator"]=="challenge"
    assert {"experiment","quiz"}<=set(destinations(doc,0))
    assert {"focus","raise_hand","check"}<=set(a["kind"] for a in doc["scenes"][0]["payload"]["actions"])

