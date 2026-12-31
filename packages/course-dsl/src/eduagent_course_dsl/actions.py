"""A teaching sequence belongs to one immutable scene in a course version."""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

Speaker = Literal["teacher", "assistant", "analysis", "challenge"]


class Cue(BaseModel):
    kind: Literal["speak", "write", "check", "advance"]
    speaker: Speaker
    text: str = ""
    target: str | None = None


class TeachingSequence(BaseModel):
    protocol: Literal["eduagent.teaching/1"] = "eduagent.teaching/1"
    version_id: UUID
    scene_id: UUID
    chapter_id: UUID
    scene_type: Literal["slide", "quiz", "interactive", "pbl", "discussion"]
    trace_id: UUID
    strategy: str
    cues: list[Cue] = Field(default_factory=list)


def compile_sequence(state, trace_id):
    scene, agent, action = state["scene"], state["agent"], state["action"]
    speaker = agent["speaker_id"]
    cues = []
    if action["message"]:
        cues.append(Cue(kind="speak", speaker=speaker, text=action["message"]))
    for peer in action.get("peers", []):
        cues.append(Cue(kind="speak", speaker=peer["speaker_id"], text=peer["message"]))
    for draw in action["whiteboard"]:
        if draw["kind"] == "write":
            cues.append(Cue(kind="write", speaker=speaker, text=draw["text"], target=draw["step"]))
    if state["result"]["correct"] is not None:
        cues.append(Cue(kind="check", speaker=speaker, target=state["event"].get("question_id")))
    if state["result"]["advance"]:
        cues.append(Cue(kind="advance", speaker=speaker))
    return TeachingSequence(version_id=state["version_id"], scene_id=scene["id"], chapter_id=scene["chapter_id"],
                            scene_type=scene["type"], trace_id=trace_id, strategy=state["decision"]["strategy"],
                            cues=cues)
