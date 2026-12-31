"""Bound the variable parts of classroom prompts. Original events remain intact."""
import json

from services.knowledge_service.app.services.search_service import terms

HISTORY_CHARS = 1800


def clip(value, limit):
    if len(value) <= limit:
        return value
    tail = limit // 4
    return value[:limit - tail - 1] + "…" + value[-tail:]


def history_budget(state):
    occupied = len(json.dumps(state["scene"]["payload"], ensure_ascii=False))
    occupied += sum(min(800, len(e["text"])) for e in state.get("evidence", []))
    return max(720, HISTORY_CHARS - occupied // 8)


def update_digest(previous, state):
    """Bounded extract of learner goals and verified outcomes, never generated answers."""
    event = state["event"]
    result = state["result"]["correct"]
    text = event.get("text","").strip()
    if result is None and not text:
        return previous
    row = {"topic":state["concept"]["title"][:58], "request":clip(text,100),
           "correct":result, "method":state["decision"]["strategy"]}
    if project := state["progress"].get(state["scene"]["id"],{}).get("project_check"):
        row["revision"] = project["revision"]
        row["passed"] = project.get("passed")
    other = [r for r in previous if r!=row]
    misses = [r for r in other if r["correct"] is False and r["topic"]!=row["topic"]]
    pinned = misses[-1:] if result is not False else []
    return pinned+[r for r in other if r not in pinned][-(3-len(pinned)):]+[row]


def compress_history(history, query, limit=HISTORY_CHARS):
    """Newest first in storage. Retain recent dialogue and relevant older questions."""
    words = set(terms(query))
    remaining = limit
    chosen = []
    seen = set()
    older = []
    for index, event in enumerate(history):
        body = (event.payload.get("message") or event.payload.get("text") or "").strip()
        if not body or body in seen:
            continue
        seen.add(body)
        speaker = event.payload.get("speaker_id") or event.actor
        if len(chosen) < 6 and remaining > 420:
            snippet = clip(body, min(360, remaining - 360))
            chosen.append((index, speaker, snippet))
            remaining -= len(snippet)
        elif event.actor == "student":
            older.append((-len(words.intersection(terms(body))), index, body))
    for _, index, body in sorted(older)[:4]:
        if remaining < 48:
            break
        snippet = clip(body, min(120, remaining))
        remaining -= len(snippet)
        chosen.append((index, "student", snippet))
    return [{"actor": actor, "payload": {"text": body}}
            for _, actor, body in sorted(chosen, reverse=True)]


def page_text(elements, limit):
    lines = []
    for item in elements:
        if not (body := item.get("text")):
            continue
        snippet = clip(body, limit)
        lines.append(snippet)
        limit -= len(snippet)
        if limit < 32:
            break
    return lines


def project_context(progress):
    """Use the learner's saved entry and first failing check, never the reference program."""
    if "project_check" in progress:
        return progress["project_check"]
    workspace = progress.get("workspace")
    if not workspace:
        return None
    revision = workspace["revision"]
    entry = workspace["entry"]
    result = {"revision": revision, "entry": entry, "code": clip(workspace["files"][entry], 1200)}
    result["plan"] = workspace.get("plan","")[:900]
    result["current_stage"] = workspace.get("stage")
    result["milestones"] = workspace.get("stages",[])
    run = next((item for item in workspace["runs"] if item["action"] in ("test", "preview")), None)
    if run:
        result.update(tested_revision=run["revision"], needs_rerun=run["revision"] != revision,
                      stage=run["stage"], passed=run["passed"], action=run["action"])
        failed = next((check for check in run["checks"] if not check["passed"]), None)
        if failed:
            result["failure"] = {k: clip(json.dumps(failed[k], ensure_ascii=False), 160)
                                 for k in ("name", "input", "actual", "expected", "stderr") if k in failed}
    return result

def diagnostic_hint(state):
    """A single prediction prompt from the actual run. No generated fix or hidden tests."""
    event = state["event"]
    if (state["decision"].get("intent") != "hint" or state["scene"]["type"] != "pbl"
            or state["agent"]["speaker_id"] != "assistant" or event.get("prefer_board")):
        return None
    project = project_context(state["progress"].get(state["scene"]["id"], {}))
    if not project or not project.get("failure"):
        return None
    zh = event.get("locale") != "en"
    if project["needs_rerun"]:
        return (f"失败记录来自第 {project['tested_revision']} 版。你已保存第 {project['revision']} 版，请先重新运行测试。"
                if zh else f"The failure was on revision {project['tested_revision']}. "
                f"Run the tests again on your saved revision {project['revision']}.")
    check = project["failure"]
    if check.get("stderr") not in (None, '""'):
        return ("先看第一条失败用例的错误信息。程序在哪一行停止了执行？"
                if zh else "Look at the first failing check. Which line stopped execution?")
    if zh:
        return (f"输入 {check['input']} 时，程序返回 {check['actual']}，期望是 {check['expected']}。"
                "先别改代码。用这组输入手算第一步，哪个变量的值最先和预期不同？")
    return (f"For {check['input']}, your program returned {check['actual']}. Expected {check['expected']}. "
            "Trace the first step by hand. Which variable first differs from your prediction?")
