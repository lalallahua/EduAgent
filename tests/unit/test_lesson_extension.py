import json
import pytest

from services.agent_service.app.delegation import repeats
from services.generation_service.app.experiments import Experiment,experiment_scene,grade_lab
from services.generation_service.app.graph import StudentLesson
from services.generation_service.app.lesson_quality import check_alignment


@pytest.mark.parametrize("mode,value",[("linear",11),("quadratic",35),("motion",12),("ohm",12),("energy",18)])
def test_parameter_series(mode,value):
    spec = Experiment(mode=mode,values=[1,2,3,4,5],intercept=-1)
    lab=experiment_scene(spec,"chapter","",1,True)["payload"]["state_contract"]
    assert grade_lab(lab,dict(step=2,parameter=4,prediction=value))
    assert not grade_lab(lab,dict(step=2,parameter=0,prediction=value))
    assert not grade_lab(lab,dict(step=2,parameter=2,prediction=value))
    assert not grade_lab(lab,dict(step=2,parameter=True,prediction=value))


async def test_speech_limit_is_actionable(monkeypatch):
    from fastapi import HTTPException
    from unittest.mock import AsyncMock
    from services.media_service.app import main
    from services.harness_runtime.app.providers import QuotaExceeded
    monkeypatch.setattr(main,"enforce_quota",AsyncMock(side_effect=QuotaExceeded("daily")))
    with pytest.raises(HTTPException) as exc:
        await main.synthesize_text("test",None,None,{},voice="Tina")
    assert exc.value.status_code==429


async def test_debate_cannot_end_with_one_voice(monkeypatch):
    from unittest.mock import AsyncMock
    from services.agent_service.app import delegation
    monkeypatch.setattr(delegation.director,"complete",AsyncMock(return_value='{"next":"stop"}'))
    state={"action":{"tool":"analysis","message":"First","peers":[]},"event":{"kind":"debate"},
           "scene":{"type":"slide","payload":{},"title":"Test"},"mastery":{},
           "decision":{"learning_goal":"Test","signal":"debate"}}
    pending=await delegation.rethink(state)
    assert pending["plan"]["next"]=="call_agent" and pending["plan"]["agent"]=="challenge"
    state["action"]["peers"]=[dict(tool="challenge",message="Second")]
    assert (await delegation.rethink(state))["plan"]["next"]=="stop"


def test_similar_utterances():
    assert repeats("先验算，再看边界！",[dict(said="先验算 再看边界。")])
    assert not repeats("输入为空时，下标 0 是否有效？",[dict(said="把第一项设为初始值。")])


def test_arithmetic_and_retest():
    from test_initiative import lesson_fixture
    data=json.loads(lesson_fixture()["raw"])["lessons"][0]
    data["question"]="2 + 1 = ?"
    lesson=StudentLesson.model_validate(data)
    with pytest.raises(ValueError,match="arithmetic"):
        check_alignment(lesson)
    lesson.correct_option=2
    check_alignment(lesson)
    lesson.transfer.question="2 + 1 = ？"
    with pytest.raises(ValueError,match="distinct"):
        check_alignment(lesson)
