"""Run serially on a common bilingual teaching task set. No learner data."""
import asyncio
import json
from pathlib import Path
from time import perf_counter

import httpx
from services.harness_runtime.app.providers import providers, cost_of

CASES=[
    ("color","黄色 RGB(255,255,0) 仅把绿色通道减少 90，求结果。",[255,165,0]),
    ("math","Find the bilinear interpolated value at the center of [[10,20],[30,40]].",[25]),
    ("code","Python 列表 [2,3,5,7][1::2] 的值是什么？",[3,7]),
    ("units","How many representable codes and what maximum unsigned integer for 10 bits? In order.",[1024,1023]),
]


async def run():
    results=[]
    async with httpx.AsyncClient(timeout=60) as client:
        for task in ("chat","slides","review"):
            item=providers(task)[0]
            rows=[]
            for name,prompt,target in CASES:
                body={"model":item.model,"max_tokens":350,"response_format":{"type":"json_object"},
                      "messages":[{"role":"system","content":'JSON only. Output {"answer":[numbers],"explanation":"one short sentence"}.'},
                                  {"role":"user","content":prompt}]}
                if item.name in ("kimi","deepseek"):
                    body["thinking"]={"type":"disabled"}
                else:
                    body["thinking_budget"]=128
                if item.name=="kimi":
                    await asyncio.sleep(17)
                start=perf_counter()
                result=await client.post(item.base_url.rstrip("/")+"/chat/completions",json=body,
                    headers={"Authorization":"Bearer "+item.api_key.get_secret_value()})
                row={"case":name,"ms":round(1000*(perf_counter()-start)),"status":result.status_code,"correct":False}
                if result.is_success:
                    reply=result.json()
                    usage=reply["usage"]
                    content=reply["choices"][0]["message"]["content"]
                    try:
                        answer=json.loads(content)["answer"]
                    except (ValueError,TypeError,KeyError):
                        answer=None
                    row.update(correct=answer==target,answer=answer,tokens=usage["total_tokens"],
                               cost=cost_of(item,usage["prompt_tokens"],usage["completion_tokens"]))
                rows.append(row)
            print(item.model,sum(x["correct"] for x in rows),[x["status"] for x in rows],flush=True)
            results.append({"model":item.model,"cases":rows})
    Path(__file__).with_name("model_results.json").write_text(json.dumps(results,indent=2),encoding="utf8")


if __name__=="__main__":
    asyncio.run(run())
