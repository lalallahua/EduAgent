"""Small, labelled, bilingual comparisons. Run with python -m eval.orchestration.study_benchmark."""
import asyncio
import json
from math import log2, sqrt
from pathlib import Path
from statistics import fmean

from services.agent_service.app.graph import decide, route
from .lesson_cases import lesson_cases
from services.knowledge_service.app.services.embeddings import get_embedding_provider
from services.knowledge_service.app.services.search_service import rank
from services.learner_service.app.learning import PRIOR

CASES = [
    ("RGB 是红绿蓝三色光的加色模型，黄色由红绿叠加得到。", "如何用光合成黄色", "Which lights make yellow?"),
    ("CMYK 印刷使用青品红黄黑四种墨水，属于减色混合。", "印刷时的四种油墨", "Which inks are used for printing?"),
    ("无符号 8 位整数的范围是 0 到 255。", "8 位像素最大值", "Largest unsigned byte"),
    ("像素密度 PPI 衡量屏幕每英寸的像素数。", "每英寸像素如何衡量", "How is pixel density measured?"),
    ("Python 闭包保留对外层函数局部变量的引用。", "返回函数怎么访问外层变量", "What captures a local variable?"),
    ("装饰器接收一个函数并用另一个函数扩展其行为。", "如何包装函数来扩展功能", "How do decorators work?"),
    ("生成器通过 yield 暂停执行，按需返回下一个元素。", "yield 为什么能暂停", "Which keyword suspends a generator?"),
    ("栈按照后进先出顺序移除元素。", "哪种结构后进先出", "Last in first out"),
    ("队列使用先进先出顺序，先到的请求先服务。", "先进先出的请求结构", "Which structure processes arrivals in order?"),
    ("二分查找在有序序列上反复缩小一半的查找范围。", "有序数组如何折半搜索", "Halving the search space"),
    ("梯度下降沿着负梯度方向更新参数，使损失逐步下降。", "最小化损失时如何更新参数", "Which way do we step to lower loss?"),
    ("注意力机制根据查询和键的相似性对值向量加权。", "注意力中的键有什么作用", "What weights values by query similarity?"),
    ("最近邻插值在等距时约定选择较小下标，中心点采样 100。","四点等距取小下标","Nearest neighbor with a tie"),
    ("双线性插值在中心点计算四个邻点的均值，示例得到 125。","查询点在中心如何加权","Bilinear interpolation at midpoint"),
    ("MSE 是预测与真实值差的平方的平均值。","MSE 的定义","Mean squared error definition"),
    ("RMSE 先算平方差均值再开平方，量纲与原始数值相同。","RMSE 为何与原数据单位一致","Root of mean squared error"),
    ("MAE 统计误差绝对值的算术平均。","MAE 怎么算","Average absolute deviation of predictions"),
    ("16 位无符号整数的最大值是 65535。","16 位像素最大值","Maximum for a 16-bit unsigned value"),
    ("8 位有符号整数取值从 -128 到 127。","8 位有符号整数最大值","Maximum signed 8-bit value"),
    ("RGB 的蓝色通道在索引 2，OpenCV 默认 BGR 数组中蓝色通道索引为 0。","OpenCV的蓝通道位置","Where does BGR put blue?"),
    ("Python 的 yield from 把迭代委托给子生成器。","委托其他生成器的语法","Delegating to another generator"),
    ("栈帧中的函数局部变量通常随函数返回而释放。","函数返回后栈帧如何变化","Lifetime of ordinary stack frames"),
    ("双端队列的两端都能添加和移除元素。","允许两头入队和出队","Insert and remove at either end"),
    ("学习率过大会导致损失震荡甚至发散。","步长过大损失不降","Overshooting with large learning rate"),
    ("亮度 Y 近似为 0.299R + 0.587G + 0.114B。","RGB转灰度中的0.587","Coefficient for green in luminance"),
    ("Precision 等于真正例除以全部预测正例，关注误报。","预测为正的有多少正确","Which metric penalizes false positives?"),
    ("Recall 等于真正例除以全部实际正例，关注漏报。","实际正类找回了多少","Which metric measures missed positives?"),
    ("F1 是 Precision 和 Recall 的调和平均数。","查准和查全的调和平均","Harmonic mean of precision and recall"),
]
ROLES = [
    ("老师，请解释本页", "teacher"), ("助教，请给提示", "assistant"), ("质疑型同学，请给反例", "challenge"),
    ("分析型同学，请举例", "analysis"), ("能给我一个提示吗", "assistant"), ("光的三原色是什么", "teacher"),
    ("Teacher, explain the example", "teacher"), ("Assistant, help me", "assistant"),
    ("Skeptical classmate, challenge this", "challenge"), ("Analytical classmate, explain", "analysis"),
    ("Give me a hint", "assistant"), ("Where did we stop?", "teacher"),
]


def similarity(a, b):
    dot = sum(x*y for x, y in zip(a, b, strict=True))
    return dot / sqrt(sum(x*x for x in a) * sum(y*y for y in b))


def router_score(policy):
    live=json.loads(Path(__file__).with_name("classroom_results.json").read_text(encoding="utf8"))
    hits = []
    for question, expected in ROLES+[(row["question"],row["expected"]) for row in live]:
        state = {"policy": policy, "event": {"kind": "ask", "text": question}, "scene": {"type": "slide"},
                 "mastery": PRIOR, "concept": {"title": "RGB"}, "evidence": [], "has_materials": False}
        state.update(decide(state))
        hit = route(state)["agent"]["speaker_id"] == expected
        hits.append(hit)
    return {"samples": len(hits), "hits": sum(hits), "accuracy": round(fmean(hits), 4)}


async def benchmark():
    provider = get_embedding_provider()
    questions = [(i, query) for i, (_, zh, en) in enumerate(CASES) for query in (zh, en)]
    examples=list(lesson_cases())
    corpus=CASES+examples
    questions.extend((i,q) for i,(_,q,_) in enumerate(examples,len(CASES)))
    vectors = await provider.embed([c[0] for c in corpus] + [q for _, q in questions])
    metrics = {}
    detail = [{"query":q,"expected":i,"source":corpus[i][2] if i>=len(CASES) else "fixed"} for i,q in questions]
    for mode in ("vector", "bm25", "rrf", "hybrid"):
        positions = []
        for (target, query), vector in zip(questions, vectors[len(corpus):], strict=True):
            pool = []
            for i, (body, _, _) in enumerate(corpus):
                score = similarity(vector, vectors[i])
                pool.append({"i": i, "text": body, "similarity": score, "distance": 1-score})
            ranked = rank(query, pool, mode)
            pos = next(n for n, r in enumerate(ranked, 1) if r["i"] == target)
            positions.append(pos if mode != "bm25" or ranked[pos-1]["bm25"] else None)
        for row,pos in zip(detail,positions,strict=True):
            row[mode]=pos
        metrics[mode] = {"samples": len(positions),
                         "recall5": round(fmean(int(bool(p and p <= 5)) for p in positions), 4),
                         "mrr": round(fmean(1/p if p else 0 for p in positions), 4),
                         "ndcg5": round(fmean(1/log2(1+p) if p and p <= 5 else 0 for p in positions), 4)}
    course_pages=[r for r in detail if r["source"]!="fixed"]
    paired={mode:{"improved":sum(r["hybrid"] < r[mode] for r in detail),
                  "declined":sum(r["hybrid"] > r[mode] for r in detail)} for mode in ("vector","rrf")}
    report = {"model": provider.model, "paired":paired,
              "lesson_page_mrr":{mode:round(fmean(1/(r[mode] or float("inf")) for r in course_pages),4) for mode in metrics}, "documents": len(corpus), "positions":detail, "retrieval": metrics,
              "routing": {policy: router_score(policy) for policy in ("teacher_only", "adaptive")}}
    output = json.dumps(report, indent=2, ensure_ascii=False)
    Path(__file__).with_name("study_results.json").write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    asyncio.run(benchmark())
