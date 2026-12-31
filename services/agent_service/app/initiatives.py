"""Classroom signals are derived from committed learning state, never from a client prompt."""
from services.agent_service.app.context import project_context


def intervention(document, index, progress):
    scenes = document["scenes"]
    scene = scenes[index]
    kind = scene["type"]
    if kind == "slide":
        actions = scene.get("payload",{}).get("actions", [])
        for cue in actions:
            if cue.get("kind") == "raise_hand" and cue.get("topic"):
                return {"trigger":"lecture", "topic":cue["topic"][:500],"suggestion":cue.get("follow_up"),
                        "initiator":"challenge" if cue.get("speaker")=="challenge" else "analysis"}
        # Existing published lessons have no embedded cues. Derive one without rewriting them.
        chapter = [s for s in scenes if s["chapter_id"]==scene["chapter_id"]]
        if any(c.get("kind")=="raise_hand" for s in chapter for c in s.get("payload",{}).get("actions", [])):
            return None
        if scene == next((s for s in chapter if s["type"]=="slide"),None):
            return {"trigger":"lecture","topic":scene["title"],"initiator":"analysis"}
    if kind == "pbl":
        report = project_context(progress)
        if report and report.get("failure") and not report.get("needs_rerun"):
            return {"trigger":"project","topic":report.get("stage") or scene["title"],
                    "revision":report["revision"],"initiator":"coder"}
    if kind == "quiz" and progress.get("miss_streak",0)>=2:
        quiz = progress.get("quiz",{})
        if quiz.get("state",{}).get("phase")=="reviewed":
            return {"trigger":"mistake","topic":scene["title"],"initiator":"assistant"}
    return None


def destinations(document, index):
    scene = document["scenes"][index]
    if scene["type"] not in ("slide","discussion"):
        return {}
    targets = {}
    for i,s in enumerate(document["scenes"]):
        if s["chapter_id"] != scene["chapter_id"] or i==index:
            continue
        if s["type"]=="slide":
            if i<index:
                targets["previous_slide"] = i
            else:
                targets.setdefault("next_slide",i)
        if s["type"]=="interactive":
            targets.setdefault("experiment",i)
        if s["type"]=="quiz" and (s["payload"].get("feedback_policy") or {}).get("learning_phase") not in ("transfer","retest"):
            targets.setdefault("quiz",i)
    return {key:{"index":i,"title":document["scenes"][i]["title"]} for key,i in targets.items()}
