import re

ASK_INTENTS = (
    ("resume_point", (
        r"(?:刚才|之前|上回).*停在?哪|上次听到哪|听到哪一段|讲到哪一段|上次.*(?:学到|讲到|看到|停在)哪|"
        r"保存的(?:播放|听讲|学习)进度|where did (?:i|we) (?:leave off|stop)|saved playback position"
    )),
    ("source", r"原文依据|出处|来源|资料在哪|引用|citation|source|reference"),
    ("hint", r"从哪下手|别直接|不要.*答案|no spoilers|nudge|给.{0,5}提示|提示一下|只给.{0,3}线索|引导我|(?:我|这里|这一步).{0,4}卡住|(?:没|不)(?:弄|听)?懂.{0,8}(?:提示|帮我)|\b(?:i have no clue|i(?: am|.m) stuck)\b|\bhint\b|\b(?:give me|get|have|offer) (?:a |one )?clue\b"),
    ("comparison", r"区别|对比|比较|相同|difference|compare|versus|\bvs\b"),
    ("example", r"举例|例子|举个|示范|走一遍|example|walk (?:me )?through"),
    ("summary", r"总结|归纳|回顾|复习|summary|summari[sz]e|recap"),
    ("definition", r"是什么|什么是|定义|什么意思|what (?:is|are)|meaning|define"),
    ("diagnosis", r"哪里错|为什么错|怎么判断|核对|what went wrong|why (?:am i|is it) wrong"),
    ("application", r"怎么用|如何使用|应用|how (?:do i|can i) use|application"),
    ("mechanism", r"为什么|原理|怎样工作|\bwhy\b|how does .* work"),
)


def classroom_intent(event):
    if event["kind"] != "ask":
        return event["kind"]
    question = event.get("text", "")
    if re.search(r"^why (?:must|does|should) (?:the )?(?:teacher|assistant) ", question, re.IGNORECASE):
        return "mechanism"
    return next((name for name, pattern in ASK_INTENTS if re.search(pattern, question, re.IGNORECASE)), "question")


# Match forms of address, not incidental mentions such as “老师和助教有什么区别”.
ADDRESS = re.compile(
    r"(?:^|[，,。！？!?]\s*)(?:我想先听听|能不能|能否|能请|可以|请|麻烦|让|邀请|找|一位|一个|\s)*"
    r"(?:please\s+)?(?:(?:can|could|would)\s+(?:you\s+)?)?"
    r"(?:(?:ask|let|invite)\s+)?(?:(?:the|a|an|my)\s+)?[@＠]?(?:AI\s*)?"
    r"(?P<name>助教|老师|教师|分析型同学|反方同学|质疑型同学|同学|"
    r"(?:teaching assistant|assistant|ta|teacher|analytical classmate|skeptical classmate|classmate)\b)"
    r"(?=$|[\s，,:：、！!]|请|能|帮|结合|根据|基于|先|来|给|用|再|说|讲|举|画|提示|解释|回答|指出|提出|反驳|分析|补充|的观点|怎么看|带我|对比|总结)",
    re.IGNORECASE,
)


def requested_speaker(text: str) -> str | None:
    match = ADDRESS.search(text)
    if not match:
        return None
    name = match["name"].lower()
    if name in {"助教", "teaching assistant", "assistant", "ta"}:
        return "assistant"
    if name in {"老师", "教师", "teacher"}:
        return "teacher"
    if name in {"反方同学","质疑型同学", "skeptical classmate"} or (
        name in {"同学", "classmate"} and re.search(r"反驳|反例|质疑|counterexample|challenge", text, re.IGNORECASE)
    ):
        return "challenge"
    return "analysis"
