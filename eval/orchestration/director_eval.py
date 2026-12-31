"""Compare bounded director moves with the rules-only policy on frozen requests."""
import asyncio
import json
import sys
from pathlib import Path
from statistics import median
from math import ceil
from time import perf_counter
from uuid import UUID

from services.agent_service.app.graph import controller, decide
from services.harness_runtime.app.providers import current_actor,current_budget
from services.course_service.app.db.session import engine


def action(decision):
    if decision.get("director"):
        return decision["director"]["action"]
    return "hint" if decision["intent"]=="hint" else "respond"


async def evaluate(actor, target, holdout=False):
    if not engine.url.database.startswith("edu_live_"):
        raise ValueError("Use a separate verification account/database")
    current_actor.set(actor)
    rows=[]
    dataset="director_holdout.json" if holdout else "director_cases.json"
    cases=json.loads(Path(__file__).with_name(dataset).read_text(encoding="utf8"))
    for *topics,text,expected in cases:
        topic=topics[0] if topics else "数组求和"
        state={"event":{"kind":"ask","text":text},"policy":"adaptive","mastery":{"attempts":0,"mastery":.5},
               "concept":{"title":topic},"scene":{"type":"slide","title":topic},
               "has_materials":False,"evidence":[]}
        base=decide(state)["decision"]
        budget={"tokens":0,"token_limit":2000}
        current_budget.set(budget)
        start=perf_counter()
        try:
            result=(await controller(state))["decision"]
            actual=action(result)
            source=result.get("director_status") or ("director" if result.get("director") else "protected")
        except Exception as error:
            actual="failed"
            source=type(error).__name__
        row=dict(topic=topic,request=text,expected=expected,rule=action(base),actual=actual,source=source,
                 error=None if expected==actual else source,ms=round(1000*(perf_counter()-start)),tokens=budget["tokens"])
        rows.append(row)
        ms=sorted(r["ms"] for r in rows if r["actual"]!="failed")
        summary={k:sum(r[k]==r["expected"] for r in rows) for k in ("rule","actual")}
        if ms:
            summary.update(p50=median(ms),p95=ms[ceil(.95*len(ms))-1])
        target.write_text(json.dumps({"summary":summary,"cases":rows},indent=2,ensure_ascii=False))
        print(row,flush=True)


if __name__=="__main__":
    asyncio.run(evaluate(UUID(sys.argv[2]),Path(sys.argv[3]), "--holdout" in sys.argv[4:]))
