from typing import Literal

TeacherStyle = Literal["guided", "examples", "socratic"]
LectureEdition = Literal["narration", "detailed", "legacy"]

TEACHER_STYLES = {
    "guided": "Teach patiently. Introduce one idea at a time and check understanding after explaining it.",
    "examples": "Start with a concrete example. Use it to explain the principle and show a second application.",
    "socratic": "Ask a focused question before explaining a key idea. Give the learner a clue and guide them to the answer.",
}

TEACHER_VOICES = {"guided": "Tina", "examples": "Ethan", "socratic": "Harvey"}
CLASSROOM_VOICES = {"ta": "Bea", "analysis": "Chloe", "challenge": "Emilien"}

METHODS = {
    "diagnose": "Isolate one mistaken assumption. Give a minimal contrasting case and ask for the next step.",
    "transfer": "Ask for a prediction in a different setting before giving the general rule.",
    "worked": "Show a worked example with one checkable intermediate result.",
    "compare": "Compare two alternatives under identical conditions. State when each fails.",
    "retrieve": "Ask for a short recall from memory, then give one cue.",
    "trace": "Follow one input through the code and identify the first divergent value.",
    "verify": "Answer strictly from the available evidence and mark missing facts.",
    "direct": "Give the direct explanation first.",
}


def strategy(event, scene, intent, mastery, adaptive):
    if intent in {"source", "resume_point"}:
        return "verify", "explicit_intent"
    if event["kind"] in {"answer", "interactive", "end_discussion", "advance"}:
        return "direct", "assessment_or_navigation"
    if scene["type"] == "pbl":
        return "trace", "project_state"
    if intent in {"hint", "diagnosis"} or scene["type"] == "quiz":
        return "diagnose", "requested_hint" if scene["type"] != "quiz" else "protect_assessment"
    if adaptive and mastery.get("recent_errors"):
        return "diagnose", "unresolved_error"
    if intent in {"comparison", "debate"}:
        return "compare", "competing_explanations"
    if intent in {"example", "whiteboard"} or event.get("prefer_board"):
        return "worked", "demonstration"
    if adaptive and mastery["attempts"] >= 2 and mastery["mastery"] >= .75:
        return "transfer", "secure_mastery"
    if intent in {"review", "summary"}:
        return "retrieve", "recall"
    return "direct", "new_concept"
