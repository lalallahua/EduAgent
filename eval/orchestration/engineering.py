"""Offline contracts, optional real embedding comparison and read-only DB aggregates."""
import argparse
import asyncio
from datetime import UTC, datetime
import json
from statistics import fmean
from types import SimpleNamespace

from sqlalchemy import text

from services.agent_service.app.classroom import peer_plan
from services.agent_service.app.context import compress_history
from services.agent_service.app.graph import decide, route
from services.course_service.app.db.session import AsyncSessionLocal
from services.knowledge_service.app.services.embeddings import get_embedding_provider
from services.knowledge_service.app.services.search_service import rank
from .study_benchmark import CASES, router_score, similarity

# Contract fixtures include identical prompts under different learner states.
ROUTES = [
    ("这段循环为什么这样写？", "new", "teacher"),
    ("这段循环为什么这样写？", "stuck", "assistant+analysis"),
    ("这段循环为什么这样写？", "secure", "challenge"),
    ("请助教讲讲初始化", "stuck", "assistant"),
    ("TA, explain the first step", "stuck", "assistant"),
    ("只给一个提示", "stuck", "assistant"),
    ("Give me a hint", "secure", "assistant"),
    ("老师，请给一个例子", "stuck", "teacher"),
    ("Skeptical classmate, challenge the claim", "new", "challenge"),
    ("分别比较两者的区别", "secure", "teacher"),
    ("Where did we stop?", "stuck", "teacher"),
    ("请给出来源", "stuck", "teacher"),
    ("What is an accumulator?", "new", "teacher"),
    ("What is an accumulator?", "secure", "challenge"),
    ("What is an accumulator?", "stuck", "assistant+analysis"),
    ("Could I get a clue?", "new", "assistant"),
    ("我还是没弄懂，能引导我一下吗？", "new", "assistant"),
    ("能请质疑型同学举例吗？", "new", "challenge"),
    ("老师和助教有什么区别？", "new", "teacher"),
    ("请分析型同学举例", "secure", "analysis"),
]

# A separate phrasing check, reported apart from the development fixtures.
PROBE = [
    ("请引导我做第一步", "new", "assistant"),
    ("May I have a clue before I try?", "secure", "assistant"),
    ("能请分析型同学说说吗", "new", "analysis"),
    ("Why must the teacher give a hint?", "new", "teacher"),
    ("这个公式的线索来源在哪？", "new", "teacher"),
    ("I have no clue how to begin", "new", "assistant"),
    ("我有点卡住了", "new", "assistant"),
    ("质疑型同学和老师的区别是什么", "new", "teacher"),
    ("Explain the loop", "stuck", "assistant+analysis"),
    ("Explain the loop", "secure", "challenge"),
]

# Written after the routing rules were frozen. Keep misses when reporting the first run.
UNSEEN = [
    ("这条边为什么不参与计算？", "new", "teacher"),
    ("这条边为什么不参与计算？", "stuck", "assistant+analysis"),
    ("这条边为什么不参与计算？", "secure", "challenge"),
    ("@助教，能带我走一步吗", "stuck", "assistant"),
    ("我不知道从哪下手，别直接说答案。", "new", "assistant"),
    ("我想先听听反方同学的观点。", "new", "challenge"),
    ("分析型同学，请用一组数据说明。", "stuck", "analysis"),
    ("请老师解释为什么不是 O(n)", "secure", "teacher"),
    ("我刚才停在哪一页？", "secure", "teacher"),
    ("这句话有原文依据吗？", "stuck", "teacher"),
    ("How does a queue handle a burst?", "new", "teacher"),
    ("How does a queue handle a burst?", "stuck", "assistant+analysis"),
    ("How does a queue handle a burst?", "secure", "challenge"),
    ("Just a nudge please, no spoilers.", "new", "assistant"),
    ("Could the analytical classmate provide some numbers?", "secure", "analysis"),
    ("@TA, help me find my first error.", "stuck", "assistant"),
    ("Teacher, can you check my example?", "stuck", "teacher"),
    ("I am stuck on the second line.", "new", "assistant"),
    ("What source supports this claim?", "stuck", "teacher"),
    ("Skeptical classmate, where does this fail?", "stuck", "challenge"),
]

# New topics and bilingual queries. Do not use the scores to tune ranking.
EXTRA = [
    ("稳定排序保留相等键的原有顺序。", "同分的两人排完还按报名先后吗", "Keep the input order of ties"),
    ("原地排序强调额外存储开销小。", "哪种排序特性限制辅助空间", "Sorting with little auxiliary memory"),
    ("广度优先按距离分层，用队列访问邻居。", "无权图最少跳数用哪种遍历", "Traversal by layers in unweighted graphs"),
    ("深度优先沿分支深入后回溯，用栈保存路径。", "走到尽头再退回的遍历", "Which traversal backtracks along a path?"),
    ("数据库索引加快查询但增加写入成本。", "为什么加速查找会拖慢插入", "What trades faster lookup for slower writes?"),
    ("数据库事务具有原子性，失败时可以回滚。", "一组写操作要么都做要么都不做", "Undo changes when one operation fails"),
    ("中位数将有序数据分成两半，对极端值不敏感。", "收入分布有离群值时用哪个位置量", "Middle value resistant to outliers"),
    ("均值等于各项之和除以项数，易受极端值影响。", "求和后按人数平均分配", "Sum divided by sample count"),
    ("数组的 map 逐项转换元素，保留长度。", "想把每项都乘二而不改变项数", "Transform each array element"),
    ("数组的 filter 仅保留通过条件的元素。", "筛出大于零的数", "Keep only entries satisfying a predicate"),
    ("数组的 reduce 通过累加器将多项汇总成一个值。", "如何把整列金额合成一个总数", "Fold values into an accumulator"),
    ("空数组调用 reduce 如果没有初始值会抛出类型错误。", "没有元素时忘写初值会怎样", "Why did reducing an empty list throw?"),
]


def routing(cases):
    results = {}
    for policy in ("teacher_only", "history", "adaptive"):
        failures = []
        for question, level, expected in cases:
            mastery = {"attempts": 0 if level == "new" else 2, "mastery": {"new": .5, "stuck": .25, "secure": .75}[level],
                       "recent_errors": [{"item": "q"}] if level == "stuck" else []}
            state = {"policy": policy, "event": {"kind": "ask", "text": question}, "scene": {"type": "slide"},
                     "mastery": mastery, "concept": {"title": "Array"}, "evidence": [], "has_materials": False}
            state.update(decide(state))
            state.update(route(state))
            actual = state["agent"]["speaker_id"]
            peer = peer_plan(state, actual)
            if peer:
                actual += "+" + peer["speaker"]
            if actual != expected:
                failures.append(dict(question=question, level=level, expected=expected, actual=actual))
        results[policy] = {"n": len(cases), "hits": len(cases)-len(failures), "misses": failures,
                           "prior_single_speaker_set": router_score(policy)}
    return results


def history_comparison():
    results = []
    for depth in (2, 8, 14, 20):
        events = []
        for i in range(24):
            body = ("累加器初值 NaN" if i == depth else f"第{i}步") + "，请说明这里的过程和结果" * 44
            events.append(SimpleNamespace(actor="student" if i % 2 == 0 else "teacher", payload={"text": body}))
        old = [e.payload["text"][:500] for e in events[:8]]
        old.append("Prior questions: " + " / ".join(e.payload["text"][:90] for e in events[8:16:2]))
        compact = [m["payload"]["text"] for m in compress_history(events, "累加器为什么是 NaN")]
        results.append({"depth": depth, **{key: {"chars": sum(map(len, items)), "anchor": any("NaN" in s for s in items)}
                        for key, items in (("previous", old), ("bounded", compact))}})
    return results


async def retrieval():
    provider = get_embedding_provider()
    corpus = [row[0] for row in EXTRA + CASES]
    questions = [(i, q) for i, row in enumerate(EXTRA) for q in row[1:]]
    vectors = await provider.embed(corpus + [q for _, q in questions])
    positions = []
    for (i, q), vector in zip(questions, vectors[len(corpus):], strict=True):
        pool = []
        for j, body in enumerate(corpus):
            score = similarity(vector, vectors[j])
            pool.append({"i": j, "text": body, "similarity": score, "distance": 1-score})
        row = {"query": q, "target": i}
        for mode in ("bm25", "vector", "rrf", "hybrid"):
            ordered = rank(q, [item.copy() for item in pool], mode)
            pos = next(k for k, doc in enumerate(ordered, 1) if doc["i"] == i)
            row[mode] = pos if mode != "bm25" or ordered[pos-1]["bm25"] else None
        positions.append(row)
    metrics = {}
    for mode in ("bm25", "vector", "rrf", "hybrid"):
        ranks = [r[mode] for r in positions]
        metrics[mode] = {"hit1": ranks.count(1), "hit5": sum(p is not None and p <= 5 for p in ranks),
                         "mrr": round(fmean(1/p if p else 0 for p in ranks), 4)}
    return {"documents": len(corpus), "queries": len(questions), "model": provider.model,
            "metrics": metrics, "positions": positions}


async def operational():
    async with AsyncSessionLocal.begin() as db:
        await db.execute(text("SET TRANSACTION READ ONLY"))
        summary = {}
        for table in ("learning_jobs", "agent_runs"):
            summary[table] = dict((await db.execute(text(f"SELECT status,count(*) FROM {table} GROUP BY status"))).all())
        summary["turns"] = [dict(r) for r in (await db.execute(text("""
            SELECT r.state->'event'->>'kind' AS kind, count(*) AS total,
                count(*) FILTER (WHERE r.status='success') AS successes,
                count(t.latency_ms) FILTER (WHERE r.status='success') AS timed,
                percentile_disc(.5) WITHIN GROUP (ORDER BY t.latency_ms) FILTER (WHERE r.status='success') AS p50_ms,
                percentile_disc(.95) WITHIN GROUP (ORDER BY t.latency_ms) FILTER (WHERE r.status='success') AS p95_ms
            FROM agent_runs r JOIN traces t ON r.id=t.id GROUP BY 1 ORDER BY 1
        """))).mappings()]
        summary["assessments"] = [dict(r) for r in (await db.execute(text("""
            SELECT CASE WHEN detail->>'origin'='scripted' THEN 'scripted' ELSE 'other_or_unknown' END AS origin,
                detail->>'phase' AS phase, count(*) AS items, count(DISTINCT trace_id) AS submissions
            FROM learning_events GROUP BY 1,2 ORDER BY 1,2
        """))).mappings()]
        summary["first_pairs"] = [dict(r) for r in (await db.execute(text("""
            WITH attempts AS (
              SELECT session_id, student_id, concept_key, scene_id, trace_id, kind,
                coalesce(detail->>'origin'='scripted',false) AS scripted,
                detail->>'phase' AS phase, detail->>'after_trace_id' AS previous,
                array_agg(detail->>'question_id') AS questions, min(created_at) AS submitted,
                avg(score) AS score
              FROM learning_events GROUP BY 1,2,3,4,5,6,7,8,9
            ), pairs AS (
              SELECT DISTINCT ON (p.scripted,p.session_id,p.concept_key,p.phase)
                p.scripted,p.phase,p.student_id,p.session_id,p.concept_key,p.score,b.score AS before
              FROM attempts p JOIN traces t ON t.id::text=p.previous AND t.actor_id=p.student_id
                AND t.operation='classroom.turn' AND t.status='success' AND t.started_at<p.submitted
                AND t.input_json->>'session_id'=p.session_id::text
              JOIN LATERAL (
                 SELECT base.score FROM attempts base
                 WHERE base.session_id=p.session_id AND base.concept_key=p.concept_key
                   AND base.scripted=p.scripted AND base.submitted<t.started_at
                   AND base.phase='independent' AND base.kind='quiz' AND base.scene_id<>p.scene_id
                   AND NOT (base.questions && p.questions)
                 ORDER BY base.submitted DESC,base.trace_id LIMIT 1
              ) b ON true
              WHERE p.phase IN ('retest','transfer') AND p.kind='quiz'
              ORDER BY p.scripted,p.session_id,p.concept_key,p.phase,p.submitted,p.trace_id
            )
            SELECT CASE WHEN scripted THEN 'scripted' ELSE 'other_or_unknown' END AS origin,
                phase,count(*) AS pairs,count(DISTINCT student_id) AS accounts,
                avg(before)::float AS pre,avg(score)::float AS post,avg(score-before)::float AS delta
            FROM pairs GROUP BY 1,2 ORDER BY 1,2
        """))).mappings()]
        return summary


async def main(args):
    report = {"at": datetime.now(UTC).isoformat(), "routing": routing(ROUTES), "phrase_probe": routing(PROBE),
              "frozen_rule_check": routing(UNSEEN), "synthetic_history": history_comparison()}
    if args.database:
        report["historical_snapshot"] = await operational()
    if args.embeddings:
        report["new_retrieval_set"] = await retrieval()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", action="store_true", help="Include anonymous counts and latency percentiles")
    parser.add_argument("--embeddings", action="store_true", help="Call the configured embedding provider")
    asyncio.run(main(parser.parse_args()))
