"""Exercise real event sources on an isolated published lab + project course."""
import asyncio
import json
import sys
from pathlib import Path
from uuid import UUID, uuid4
import httpx
from services.agent_service.app.main import published_document
from services.course_service.app.db.session import AsyncSessionLocal, engine


async def run(actor,version,out):
    assert engine.url.database.startswith("edu_live_")
    async with AsyncSessionLocal() as db:
        doc=await published_document(db,version,actor)
    rows=[]
    async with httpx.AsyncClient(base_url="http://127.0.0.1:18004",headers={"X-User-Id":str(actor)},timeout=235) as client:
        room=(await client.post("/classrooms",json={"version_id":str(version)})).raise_for_status().json()
        prefix="/classrooms/"+room["id"]
        async def go(kind):
            scene=next(s for s in doc["scenes"] if s["type"]==kind)
            (await client.post(prefix+"/navigation",json=dict(direction="scene",scene=scene["id"]))).raise_for_status()
            return scene

        async def check(trigger,**event):
            body=dict(kind="initiative",attempt_id=str(uuid4()),locale="zh-CN",**event)
            response=(await client.post(prefix+"/messages",json=body)).raise_for_status()
            lines=[json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
            assert "event: turn.completed" in response.text, response.text[-220:]
            repeated=await client.post(prefix+"/messages",json=body)
            assert "event: turn.completed" in repeated.text and "agent.action" not in repeated.text
            rows.append({"trigger":trigger,"trace":lines[0]["trace_id"],"deduplicated":True,
                         "speakers":[r["payload"]["persona"] for r in lines if r.get("type")=="agent.action"],
                         "effects":[r["payload"]["actionName"] for r in lines if r.get("type")=="classroom.effect"]})
            print(rows[-1],flush=True)
            out.write_text(json.dumps(rows,ensure_ascii=False,indent=2))
        quiz=await go("quiz")
        endpoint=prefix+"/quizzes/"+quiz["id"]
        q=quiz["payload"]["questions"][0]
        wrong=next(i for i,x in enumerate(q["options"]) if x!=q["answer"])
        trial=(await client.get(endpoint)).raise_for_status().json()
        for i in range(2):
            body=dict(attempt_id=trial["attemptId"],answers={q["id"]:str(wrong)},locale="zh-CN")
            result=(await client.post(endpoint,json=dict(phase="submitted",**body))).raise_for_status().json()
            assert result["miss_streak"]==i+1
            if not i:
                assert (await client.post(prefix+"/messages",json={"kind":"initiative"})).status_code==409
                trial=(await client.post(endpoint,json=dict(phase="retry",**body))).raise_for_status().json()
        await check("two_wrong")
        project=await go("pbl")
        endpoint=prefix+"/projects/"+project["id"]+"/workspace"
        work=(await client.get(endpoint)).raise_for_status().json()
        work["files"][work["entry"]]="export default function solve({numbers}){return {sum:numbers.length}}"
        saved=(await client.patch(endpoint,json=dict(revision=work["revision"],files=work["files"]))).raise_for_status().json()
        tested=(await client.post(endpoint,json=dict(revision=saved["revision"],action="test",attempt=str(uuid4())))).raise_for_status().json()
        assert not tested["latest"]["passed"]
        await check("failed_tests")
        await go("interactive")
        response=await client.post(prefix+"/messages",json=dict(kind="interactive",proactive=True,
            attempt_id=str(uuid4()),locale="zh-CN",interaction=dict(step=2,prediction=-1)))
        response.raise_for_status()
        assert "event: turn.completed" in response.text and "event: agent.action" in response.text,response.text[-220:]
        rows.append({"trigger":"wrong_prediction","trace":json.loads(next(line[6:] for line in response.text.splitlines()
                     if line.startswith("data: ")))["trace_id"],"speakers":response.text.count("event: agent.action")})
        out.write_text(json.dumps(rows,ensure_ascii=False,indent=2))


if __name__=="__main__":
    asyncio.run(run(UUID(sys.argv[1]),UUID(sys.argv[2]),Path(sys.argv[3])))
