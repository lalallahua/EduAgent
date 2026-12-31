import pytest
from unittest.mock import AsyncMock

from services.agent_service.app.context import history_budget,update_digest
from services.agent_service.app.director import direct
from services.generation_service.app.experiments import Experiment, experiment_scene,grade_lab


@pytest.mark.parametrize("mode,expected",[
    ("maximum",[6,6,7,8,8]),("sum",[6,9,16,24,29]),("binary",[6,7]),("sort",[6,7,8,8,6,7,7,6,6,5])])
def test_checked_predictions(mode,expected):
    spec = Experiment(mode=mode,values=[6,3,7,8,5])
    contract = experiment_scene(spec,"chapter","",1,True)["payload"]["state_contract"]
    if mode=="sort":
        assert contract["frames"][-1]["values"]==[3,5,6,7,8]
    assert [f["value"] for f in contract["frames"]]==expected
    assert not grade_lab(contract,{"step":0,"prediction":-1,"completed":True})
    assert grade_lab(contract,{"step":0,"prediction":expected[0]})
    assert not grade_lab(contract,{"step":-1,"prediction":expected[-1]})


async def test_protected_turn_and_invalid_plan(monkeypatch):
    model=AsyncMock(return_value='{"tool":"delete"}')
    monkeypatch.setattr("services.agent_service.app.director.complete",model)
    state={"has_materials":False,"policy":"adaptive","event":{"kind":"ask","text":"one thing"},"scene":{"type":"quiz","title":"x"}}
    decision={"intent":"question","signal":"new","mastery":.5,"learning_goal":"x"}
    assert await direct(state,decision)==decision
    model.assert_not_awaited()
    state["scene"]["type"]="slide"
    assert (await direct(state,decision))["director_status"]=="invalid_choice"


def test_digest_keeps_error_and_budget_changes():
    previous=[]
    for i in range(8):
        state={"scene":{"id":"s","payload":{"text":"a"*i*1000}},"event":{"text":f"ask {i}"},
               "result":{"correct":False if not i else None},"progress":{},"concept":{"title":str(i)},
               "decision":{"strategy":"worked"}}
        previous=update_digest(previous,state)
    assert len(previous)==4 and previous[0]["correct"] is False and previous[-1]["request"]=="ask 7"
    assert history_budget(state)<history_budget({"scene":{"payload":{}}})
