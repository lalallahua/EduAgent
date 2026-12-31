"""Recompute routing ablations and first-check pairs. No calls to completion providers."""
import argparse
import asyncio
from collections import Counter
import json
from uuid import UUID

from sqlalchemy import select, text

from services.agent_service.app.graph import decide, route
from services.course_service.app.db.session import AsyncSessionLocal
from services.course_service.app.models.trace import Trace
from services.harness_runtime.app.models import AgentRun


def ablate(state):
    variants = {}
    for policy in ("teacher_only","history","adaptive"):
        sample = {**state, "policy":policy, "router_rules":{}}
        if policy != "adaptive":
            sample["mastery"] = {"attempts":0,"mastery":.5}
        sample.update(decide(sample))
        speaker = route(sample)["agent"]["speaker_id"]
        variants[policy] = {"speaker":speaker,"method":sample["decision"]["strategy"]}
    return variants


async def evaluate(session, *, scripted=False):
    async with AsyncSessionLocal() as db:
        conditions = [AgentRun.classroom_id == session, Trace.status == "success"]
        turns = await db.execute(select(AgentRun.state,Trace.output_json,Trace.latency_ms)
            .join(Trace,AgentRun.id==Trace.id).where(*conditions).order_by(Trace.started_at))
        policies = []
        for state, outcome, latency in turns:
            if state["event"]["kind"] not in ("ask","explain","review","debate","whiteboard"):
                continue
            plan = outcome.get("teaching",{})
            policies.append({"actual":outcome.get("speaker_id"),"strategy":plan.get("strategy"),
                "signal":outcome.get("signal"), "milliseconds":latency, "roles":outcome.get("role_context"),
                "actions":[s["kind"] for s in plan.get("steps",[])], "replay":ablate(state)})
        rows = (await db.execute(text("""
            SELECT e.concept_key,e.scene_id,avg(e.score) AS score,e.kind,e.detail->>'phase' AS phase,
                   array_agg(e.detail->>'question_id' ORDER BY e.trace_seq) AS question,
                   t.started_at AS intervention,min(e.created_at) AS created_at,
                   t.output_json->'teaching'->>'strategy' AS method
            FROM learning_events e LEFT JOIN traces t
              ON t.id::text=e.detail->>'after_trace_id' AND t.actor_id=e.student_id
              AND t.operation='classroom.turn' AND t.status='success'
            WHERE e.session_id=:session AND coalesce(e.detail->>'origin'='scripted',false)=:scripted
            GROUP BY e.trace_id,e.concept_key,e.scene_id,e.kind,e.detail->>'phase',t.id
            ORDER BY min(e.created_at),e.trace_id
        """),{"session":session,"scripted":scripted})).all()
    return summarize(policies,rows)


def summarize(policies, rows):
    pairs, seen = [], set()
    for row in rows:
        if row.phase not in ("transfer","retest") or not row.intervention or row.intervention>=row.created_at:
            continue
        start = next((r for r in reversed(rows) if r.concept_key==row.concept_key and
            r.phase=="independent" and r.kind=="quiz" and r.created_at<row.intervention and
            r.scene_id!=row.scene_id and set(r.question).isdisjoint(row.question)),None)
        key=(row.concept_key,row.phase)
        if not start or key in seen:
            continue
        seen.add(key)
        pairs.append({"phase":row.phase,"before":start.score,"after":row.score,
                      "delta":round(row.score-start.score,3),"method":row.method})
    changes = {policy:sum(p["replay"][policy]!=p["replay"]["adaptive"] for p in policies)
               for policy in ("teacher_only","history")}
    return {"unit":"one classroom session","turns":policies,"routing_changes_vs_adaptive":changes,
            "observations":dict(Counter(r.phase for r in rows)),
            "practice_scores":[round(r.score,3) for r in rows if r.phase=="practice"],
            "first_unassisted_pairs":pairs,
            "limits":"Policy replay measures decision changes only. Within-session score differences are descriptive."}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("session",type=UUID)
    parser.add_argument("--scripted",action="store_true",help="Report only submissions already marked scripted")
    args=parser.parse_args()
    result=asyncio.run(evaluate(args.session, scripted=args.scripted))
    result["submission_origin"]="scripted" if args.scripted else "non-scripted"
    print(json.dumps(result,ensure_ascii=False,indent=2))
