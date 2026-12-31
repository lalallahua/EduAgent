"""Policy shared by self-study planning, narration and classroom turns."""
import re
from typing import Literal

Level = Literal["beginner", "intermediate", "advanced"]
DIRECTIONS = {
    "beginner": "Start with familiar examples, define notation before use and work through the prerequisites.",
    "intermediate": "Recall prerequisites briefly, explain the mechanism and apply it in a worked example.",
    "advanced": "Assume the basics, derive key results and explore failure cases and practical trade-offs.",
}


def recommend_level(memories):
    progress = [m for m in memories if m["kind"]=="progress" and m["similarity"]>=.62 and m["attempts"]]
    if not progress:
        return "beginner"
    best = max(progress,key=lambda m:m["similarity"])
    if best["mastery"] >= .8 and best["attempts"] >= 3 and not best["mistakes"]:
        return "advanced"
    return "intermediate" if best["mastery"] >= .5 else "beginner"


def palette(topic):
    if re.search(r"数学|概率|代数|统计|微积分|物理|数学分析|calculus|algebra|physics|statistics",topic,re.I):
        return "academic"
    if re.search(r"算法|编程|机器学习|计算机|网络|图像|人工智能|python|transformer|algorithm|programming",topic,re.I):
        return "tech"
    if re.search(r"实验|化学|生物|biology|experiment|chemistry",topic,re.I):
        return "experiment"
    return "fresh"


def teaching_direction(level, interactive):
    return DIRECTIONS[level] + (" Invite the learner to predict a result at a key transition."
        if interactive else " Explain continuously without asking the learner to respond or starting discussions.")
