from types import SimpleNamespace
from uuid import uuid4

import pytest
from eduagent_course_dsl.actions import compile_sequence
from eval.orchestration.teaching_evidence import ablate, summarize
from services.agent_service.app import graph
from services.agent_service.app.main import student_scene
from services.generation_service.app.practice import Lab
from services.generation_service.app.worker import chapter_mode
from services.harness_runtime.app.sandbox import same_result
from services.learner_service.app.learning import PRIOR, update_estimate
from services.learner_service.app.quiz import next_activity
from services.learner_service.app.workspace import configuration, view


def test_versioned_teaching_cues():
    state = dict(scene=dict(id=uuid4(),chapter_id=uuid4(),type="slide"), version_id=uuid4(),
                 agent={"speaker_id":"assistant"},decision={"strategy":"diagnose"},
                 action={"message":"Notice the input", "peers":[dict(speaker_id="analysis",message="Try zero")],
                         "whiteboard":[{"kind":"clear"},{"kind":"write","text":"0","step":"1"}]},
                 result={"correct":None,"advance":False})
    plan = compile_sequence(state,uuid4())
    assert plan.scene_id==state["scene"]["id"] and plan.version_id==state["version_id"]
    assert [(c.kind,c.speaker) for c in plan.cues]==[("speak","assistant"),("speak","analysis"),("write","assistant")]


def test_role_ablation_isolates_error_evidence(monkeypatch):
    monkeypatch.setattr(graph,"providers",lambda:[SimpleNamespace(model="local")])
    state = dict(scene={"type":"slide"},concept={"title":"Loop"},event={"kind":"ask","text":"why?"},
                 mastery=dict(mastery=.35,attempts=2,recent_errors=[{"item":"a"}]),has_materials=False,evidence=[])
    runs=ablate(state)
    assert runs["adaptive"]==dict(speaker="assistant",method="diagnose")
    assert runs["history"]==dict(speaker="teacher",method="direct")
    state["mastery"]=dict(mastery=.8,attempts=4,recent_errors=[])
    assert ablate(state)["adaptive"]==dict(speaker="challenge",method="transfer")


def test_assistance_does_not_erase_error():
    wrong=update_estimate(PRIOR,0,dict(question_id="q"),"1")
    aided=update_estimate(wrong,1,dict(question_id="q",phase="assisted"),"1")
    fresh=update_estimate(wrong,1,dict(question_id="new",phase="retest",target_error="q"),"2")
    assert aided["mastery"]<fresh["mastery"] and aided["recent_errors"] and not fresh["recent_errors"]
    assert fresh["attempts"]==aided["attempts"]==2


def test_json_grading_observes_boolean_types():
    assert not same_result(True, 1)
    assert not same_result({"a": [0]}, {"a": [False]})
    assert not same_result([1], [1, 2])
    assert same_result({"a": [1.0, None], "b": False}, {"b": False, "a": [1, None]})


def test_workspace_is_executable_without_exposing_reference():
    lab=Lab(contract="Increment",reference="export default n=>n+1",
            cases=[dict(name=str(n),input_json=str(n),expected_json=str(n+1)) for n in (1,2,0)])
    raw=lab.workspace(False)
    assert lab.reference not in str(raw)
    raw["stages"]=dict(reversed(raw["stages"].items()))
    scene=dict(id="s",type="pbl",payload=dict(rubric=dict(workspace=raw),
        milestones=[{"id":"Core behavior"},{"id":"Boundaries and regression"}]))
    config=configuration(scene)
    saved=view(SimpleNamespace(state={}),scene,config)
    assert saved["stage"]=="Core behavior" and len(config.stages[saved["stages"][1]])==3
    assert student_scene(scene)["payload"]["rubric"]["workspace"]=={"enabled":True}


def test_practice_requires_distinct_inputs():
    with pytest.raises(ValueError,match="distinct"):
        Lab(contract="x",reference="x",cases=[dict(name=str(i),input_json="1",expected_json="2") for i in range(3)])


@pytest.mark.parametrize("score,phase,expected",[(0,"independent","bridge"),(1,"transfer","extend"),(1,"assisted","standard")])
def test_content_replanning(score,phase,expected):
    assert chapter_mode([SimpleNamespace(score=score,detail={"phase":phase})],[])==expected


def test_next_step_preserves_chapter_scope():
    scenes=[dict(id=str(i),chapter_id="a",title=str(i),type=t,payload={})
            for i,t in enumerate(["slide","quiz","pbl","quiz"])]
    scenes[-1]["payload"]={"feedback_policy":{"learning_phase":"transfer"}}
    assert next_activity(scenes,scenes[1],False,PRIOR)["scene"]=="0"
    assert next_activity(scenes,scenes[1],True,PRIOR)["scene"]=="2"
    assert next_activity(scenes,scenes[1],True,{**PRIOR,"mastery":.8})["scene"]=="3"


def test_pairing_requires_earlier_independent_baseline():
    def row(i,phase,score):
        return SimpleNamespace(created_at=i,question=[str(i)],scene_id=i,score=score,kind="quiz",
                               concept_key="a",phase=phase,intervention=3,method="worked")
    rows=[row(1,"independent",0),row(2,"assisted",1),row(4,"transfer",1),row(5,"transfer",0)]
    assert summarize([],rows)["first_unassisted_pairs"]==[dict(phase="transfer",before=0,after=1,delta=1,method="worked")]
    assert not summarize([],rows[1:])["first_unassisted_pairs"]


@pytest.mark.parametrize("kind",["slide","quiz","pbl","discussion"])
def test_explicit_speaker_with_contextual_verb(monkeypatch,kind):
    monkeypatch.setattr(graph,"providers",lambda:[SimpleNamespace(model="test")])
    state = dict(scene={"type":kind},concept={"title":"Loop"},
                 event={"kind":"ask","text":"请助教结合我之前的错题讲解"},
                 mastery=dict(mastery=.8,attempts=4,recent_errors=[]),has_materials=False,evidence=[])
    state.update(graph.decide(state))
    agent = graph.route(state)["agent"]
    assert (agent["speaker_id"],agent["route_reason"]) == ("assistant","learner_request")
