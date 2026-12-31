"""Run the sum-of-integers contract through an isolated live classroom, including real models."""
import argparse
import asyncio
import json
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select

from services.agent_service.app.main import published_document
from services.course_service.app.db.session import AsyncSessionLocal, engine
from services.learner_service.app.models import LearningEvent


async def exercise(version, actor, output, wrapped):
    if not engine.url.database.startswith("edu_live_"):
        raise RuntimeError("Use the dedicated edu_live_ verification database and a matching loopback agent")
    report = {"origin": "scripted", "version": str(version), "steps": []}

    def record(**step):
        report["steps"].append(step)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(step, flush=True)

    async with AsyncSessionLocal() as db:
        doc = await published_document(db, version, actor)
    chapter = doc["curriculum"]["chapters"][0]
    scenes = [s for s in doc["scenes"] if s["chapter_id"] == chapter["id"]]
    project = next(s for s in scenes if s["type"] == "pbl")
    initial, retest, transfer = [s for s in scenes if s["type"] == "quiz"]
    async with httpx.AsyncClient(base_url="http://127.0.0.1:18004", timeout=240,
                                 headers={"X-User-Id": str(actor)}) as client:
        room = (await client.post("/classrooms", json={"version_id": str(version)})).raise_for_status().json()
        url = "/classrooms/" + room["id"]
        report["session"] = room["id"]

        async def post(path, **body):
            return (await client.post(url + path, json=body)).raise_for_status()

        async def go(scene):
            r = await post("/navigation", direction="scene", scene=scene["id"])
            assert r.json()["session"]["scene"]["id"] == scene["id"]

        async def quiz(scene, correct):
            await go(scene)
            path = "/quizzes/" + scene["id"]
            attempt = (await client.get(url + path)).raise_for_status().json()
            q = scene["payload"]["questions"][0]
            index = next(i for i, option in enumerate(q["options"]) if (option == q["answer"]) == correct)
            r = await post(path, attempt_id=attempt["attemptId"], phase="submitted",
                           answers={q["id"]: str(index)}, locale="zh-CN")
            score = r.json()["state"]["results"][0]["earned"]
            record(activity=scene["title"], score=score)
            assert score == int(correct)

        async def ask(kind, question, board=False):
            r = await post("/messages", kind=kind, text=question, locale="zh-CN", prefer_board=board)
            events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
            trace = events[0]["trace_id"]
            metrics = (await client.get("/study/metrics", params={"trace_id": trace})).raise_for_status().json()
            turn = metrics["turns"][0]
            record(kind=kind, trace=trace, **{k: turn.get(k) for k in (
                "status", "speaker", "reason", "steps", "elapsed", "first", "history_chars",
                "collaboration", "planning", "recall_count", "usage", "response_source")},
                speech=[e["payload"]["message"] for e in events if e.get("type") == "agent.action"],
                writes=sum(e.get("type") == "whiteboard.action" and e["payload"]["kind"] == "write" for e in events))
            assert "event: turn.completed" in r.text

        async def run(source):
            path = "/projects/" + project["id"] + "/workspace"
            saved = (await client.get(url + path)).raise_for_status().json()
            if source:
                files = {**saved["files"], saved["entry"]: source}
                saved = (await client.patch(url + path, json={"files": files, "revision": saved["revision"]})).raise_for_status().json()
            r = (await post(path, revision=saved["revision"], action="test", attempt=str(uuid4()))).json()
            latest = r["latest"]
            record(stage=latest["stage"], revision=latest["revision"], passed=latest["passed"],
                   checks=len(latest["checks"]), completed=r["completed"])
            return latest["passed"]

        try:
            denied = await client.get(url, headers={"X-User-Id": str(uuid4())})
            assert denied.status_code == 404
            outline = (await client.get(url, params={"outline": True})).raise_for_status().json()
            assert all("payload" not in s for s in outline if s["type"] in {"quiz", "pbl"})
            record(scenes=len(outline), first_scene=room["scene"]["id"], other_actor=denied.status_code)
            audio = await client.get(url + "/lectures/" + room["scene"]["id"] + "/audio/0?locale=zh-CN",
                                     headers={"Range": "bytes=0-63"})
            record(audio_http=audio.status_code, wav=audio.content.startswith(b"RIFF"))
            await quiz(initial, False)
            await go(scenes[0])
            await ask("ask", "请助教用白板给一个提示，演示累加的第一步。", True)
            await ask("debate", "空数组求和时，初始值可以省略吗？")
            await ask("ask", "结合我之前的错题，数组求和最该检查哪一步？")
            await go(project)
            wrong = "export default function solve(input){return input.length}"
            correct = "export default function solve(input){let sum=0;for(const x of input)sum+=x;return sum}"
            if wrapped:
                wrong = "export default function solve({numbers}){return {sum:numbers.length}}"
                correct = "export default function solve({numbers}){let sum=0;for(const x of numbers)sum+=x;return {sum}}"
            assert not await run(wrong)
            await ask("ask", "请助教根据刚才失败的测试告诉我实际输出和期望有什么区别，只给一步提示。")
            assert await run(correct)
            assert await run(None)
            await quiz(retest, True)
            await quiz(transfer, True)
        finally:
            async with AsyncSessionLocal.begin() as db:
                rows = await db.scalars(select(LearningEvent).where(LearningEvent.session_id == UUID(room["id"]))
                                        .order_by(LearningEvent.created_at))
                for e in rows:
                    e.detail = {**e.detail, "origin": "scripted"}
                    record(phase=e.detail["phase"], score=e.score, linked=bool(e.detail.get("after_trace_id")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("version", type=UUID)
    parser.add_argument("actor", type=UUID)
    parser.add_argument("output", type=Path)
    parser.add_argument("--wrapped", action="store_true", help="Use {numbers: array} → {sum: number}")
    args = parser.parse_args()
    asyncio.run(exercise(args.version, args.actor, args.output, args.wrapped))
