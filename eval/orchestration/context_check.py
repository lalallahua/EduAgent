"""Synthetic history, offline from the model. cl100k_base is a token proxy only."""
import json
from types import SimpleNamespace

import tiktoken
from services.agent_service.app.context import compress_history, history_budget, update_digest


def run():
    encoding = tiktoken.get_encoding("cl100k_base")

    def tokens(messages):
        return len(encoding.encode(json.dumps(messages, ensure_ascii=False)))

    history, digest = [], []
    for i in range(40):
        question = f"练习 {i}，请解释输入数组 [{i}, -1, {i+1}] 中第二轮的下标和变量变化。"
        if i == 1:
            question = "空数组时我误把循环次数当成总和。"
        elif i == 39:
            question = "我要把函数改为查找最大值，能用负数验证吗？"
        reply = f"练习 {i}，从零开始，先将第一个数 {i} 加入累计值，再加上负数。请自己列出变量表并手算第三轮。"
        state = {"event": {"text": question}, "result": {"correct": False if i == 1 else None},
                 "concept": {"title": f"练习 {i}"}, "scene": {"id": "s"}, "progress": {},
                 "decision": {"strategy": "worked"}}
        digest = update_digest(digest, state)
        for actor, text in (("student", question), ("teacher", reply)):
            history.insert(0, SimpleNamespace(actor=actor, payload={"text": text}))

    summary = {"origin": "synthetic", "encoding": "cl100k_base", "messages": len(history),
               "raw_tokens": tokens([vars(e) for e in reversed(history)])}
    for name, size in (("short_scene", 200), ("long_scene", 9000)):
        budget = history_budget({"scene": {"payload": {"text": "文" * size}}})
        selected = compress_history(history, "空数组", budget)
        data = {"history": selected, "digest": digest}
        rendered = json.dumps(data, ensure_ascii=False)
        summary[name] = {"budget_chars": budget, "tokens_with_digest": tokens(data),
                         "old_error": "误把循环次数当成总和" in rendered,
                         "recent_request": "用负数验证" in rendered,
                         "digest_entries": len(digest)}
    return summary


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
