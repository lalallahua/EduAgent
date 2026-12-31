"""Run paired trials on labelled classroom tasks without sending learner data."""
import asyncio
import json
import random
from pathlib import Path
from statistics import fmean, pstdev
from time import perf_counter
import httpx
from .model_comparison import CASES
from services.harness_runtime.app.providers import providers, cost_of

EXTRA = [
    ("channel","8位RGB (17,248,51) 每个分量加20并截断到合法范围。",[37,255,71]),
    ("index","Python list(range(7))[::-3] produces?",[6,3,0]),
    ("ppi","横向1920像素宽16英寸，求水平PPI。",[120]),
    ("weight","Linear interpolation at t=0.75 from 24 to 40.",[36]),
    ("bits","一个像素有3个独立4位通道，可表示多少种颜色？",[4096]),
    ("batch","101 items, batch size 16, no samples dropped. How many batches and items in the last one?",[7,5]),
    ("gray","灰度样本 0,16,128,255 阈值128，等于阈值也算前景，输出0或1。",[0,0,1,1]),
    ("pool","Max pool [[2,9],[5,7]] with one 2x2 window.",[9]),
]
GROUNDED = [
    ("ties","本课矩阵 [[100,200],[50,150]]；行列从0计。等距时选择更小的下标。","课上中心点最近邻与双线性结果依次是多少？",[100,125]),
    ("rule","In exercise B, convert a byte x to its complement 255-x, then halve it rounding down.","Apply exercise B to 20 and 63.",[117,96]),
    ("order","本实验用 BGR 顺序，向蓝通道增加10，其他不变。","按本实验规则变换 [30,60,90]。",[40,60,90]),
    ("offset","A tile has width 12. Addresses start at 100 and increase row-major. Coordinates are zero-based.","In that tile find the address at row 2 column 4.",[128]),
]


async def trial(client, item, questions, run, condition):
    prompt = "Solve each teaching task independently. Missing information means []. Return JSON with answers keyed by id, each a numeric array, e.g. {\"answers\":{\"ppi\":[42]}}."
    pairs=list(questions)
    random.Random(300+run).shuffle(pairs)
    body={"model":item.model,"max_tokens":1200,"response_format":{"type":"json_object"},
          "messages":[{"role":"system","content":prompt},{"role":"user","content":json.dumps(
              {name:q for name,q,_ in pairs},ensure_ascii=False)}]}
    if item.name in ("kimi","deepseek"):
        body["thinking"]={"type":"disabled"}
    elif item.model.startswith("qwen4"):
        body["thinking_budget"]=128
    start=perf_counter()
    result=await client.post(item.base_url.rstrip("/")+"/chat/completions",json=body,
                             headers={"Authorization":"Bearer "+item.api_key.get_secret_value()})
    output=result.json() if result.is_success else {}
    usage=output.get("usage",{})
    answers={}
    if output:
        msg=output["choices"][0]["message"]["content"]
        try:
            answers=json.loads(msg)["answers"]
        except (KeyError, ValueError, TypeError):
            pass
    return {"model":item.model,"repeat":run,"condition":condition,"status":result.status_code,
            "batch_ms":round((perf_counter()-start)*1000),"tokens":usage.get("total_tokens",0),
            "cost":cost_of(item,usage.get("prompt_tokens",0),usage.get("completion_tokens",0)),
            "cases":[{"key":k,"expected":expected,"actual":answers.get(k),"correct":answers.get(k)==expected}
                     for k,_,expected in pairs]}


async def run():
    rows=[]
    last={}
    async with httpx.AsyncClient(timeout=85) as client:
        for seed in range(1,4):
            for condition in ("numeric","grounded","without_context") if seed%2 else ("without_context","grounded","numeric"):
                qs=CASES+EXTRA if condition=="numeric" else [
                    (k,source+" "+q if condition=="grounded" else q,a) for k,source,q,a in GROUNDED]
                for task in ("slides","chat","review"):
                    item=providers(task)[0]
                    if item.name=="kimi":
                        await asyncio.sleep(max(0,21-(perf_counter()-last.get(item.name,-100))))
                    last[item.name]=perf_counter()
                    row=await trial(client,item,qs,seed,condition)
                    rows.append(row)
                    print(seed,condition,item.model,row["status"],sum(c["correct"] for c in row["cases"]),flush=True)
    summary=[]
    for model,condition in dict.fromkeys((r["model"],r["condition"]) for r in rows):
        group=[r for r in rows if r["model"]==model and r["condition"]==condition]
        scores=[fmean(c["correct"] for c in r["cases"]) for r in group]
        summary.append(dict(model=model,condition=condition,repeats=len(group),samples=len(group[0]["cases"]),
                            accuracy=round(fmean(scores),4),sd=round(pstdev(scores),4),
                            failures=sum(r["status"]!=200 for r in group),
                            batch_ms=round(fmean(r["batch_ms"] for r in group))))
    Path(__file__).with_name("trials.json").write_text(json.dumps(dict(summary=summary,runs=rows),indent=2))

if __name__=="__main__":
    asyncio.run(run())
