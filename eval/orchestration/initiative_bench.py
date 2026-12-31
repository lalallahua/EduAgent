"""Ablation of routing policies. Real models on one immutable lesson. No learner writes."""
import asyncio
import json
import sys
from pathlib import Path
from time import perf_counter
from uuid import UUID

from services.agent_service.app.graph import classroom_pedagogy_graph, StudentAction
from services.agent_service.app.initiatives import intervention, destinations
from services.agent_service.app.main import published_document
from services.course_service.app.db.session import AsyncSessionLocal, engine
from services.harness_runtime.app.providers import current_actor, current_budget


CASES = [
    ("simple", "一句话解释为什么累加器通常初始化为零。"),
    ("conflict", "小林认为取数组首项作初值永远安全，小周说空数组会出错。分别检验两个立场，再给出结论。"),
    ("silent", ""),
]


async def run(actor, version, output):
    if not engine.url.database.startswith("edu_live_"):
        raise ValueError("Requires an isolated live DB")
    current_actor.set(actor)
    async with AsyncSessionLocal() as db:
        doc = await published_document(db,version,actor)
    i = next(i for i,s in enumerate(doc["scenes"]) if s["type"]=="slide" and intervention(doc,i,{}))
    scene = doc["scenes"][i]
    title = scene["title"]
    rows = []
    for name, text in CASES:
        for policy in ["teacher_only","fixed","dynamic","proactive"]:
            row = {"case":name,"policy":policy,"request":text}
            rows.append(row)
            if not text and policy!="proactive":
                row.update(status="no_trigger",tokens=0,speakers=[])
                continue
            kind = "initiative" if not text else "debate" if policy=="fixed" else "ask"
            event = StudentAction(kind=kind,locale="zh-CN",text=text).model_dump(mode="json")
            if kind=="initiative":
                signal=intervention(doc,i,{})
                event.update(signal=signal,text=signal["topic"])
            state = dict(event=event,course_title=doc["course_metadata"]["title"],scene=scene,concept={"title":title},progress={},prior_messages=[],
                         policy={"fixed":"history","teacher_only":"teacher_only"}.get(policy,"adaptive"),
                         mastery={"attempts":0,"mastery":.5,"recent_errors":[]},evidence=[],has_materials=False,
                         student_id=str(actor),course_id=doc["course_metadata"]["course_id"],version_id=str(version),
                         destinations=destinations(doc,i))
            budget=dict(tokens=0,token_limit=12000,tools=0,tool_limit=5,seconds=0,steps=0,retries=0)
            current_budget.set(budget)
            start = perf_counter()
            try:
                result=await asyncio.wait_for(classroom_pedagogy_graph.ainvoke(state),220)
                action=result["action"]
                speech=[action,*action.get("peers",[])]
                messages=[s["message"] for s in speech]
                row.update(status="success",speakers=[s.get("tool") or s.get("speaker_id") for s in speech],
                           speech=messages,exact_repeats=len(messages)-len(set(messages)),log=action.get("log",[]))
            except Exception as e:
                row.update(status="failed",error=type(e).__name__)
                print(str(e)[:180],flush=True)
            row.update(ms=round((perf_counter()-start)*1000),tokens=budget["tokens"])
            output.write_text(json.dumps({"origin":"scripted","version":str(version),"rows":rows},
                                         ensure_ascii=False,indent=2),encoding="utf8")
            print(name,policy,row["status"],row.get("speakers"),row["ms"],flush=True)


if __name__=="__main__":
    asyncio.run(run(UUID(sys.argv[1]),UUID(sys.argv[2]),Path(sys.argv[3])))
