import asyncio
from uuid import uuid4

from eduagent_course_dsl import CourseDocument
from sqlalchemy import select

from services.course_service.app.db.session import AsyncSessionLocal, engine
from services.course_service.app.models.course import Course, User
from services.generation_service.app.main import save_document
from services.harness_runtime.app.providers import settings

TITLE = "RGB 混色课堂"


async def seed():
    owner = settings.ops_admin_id
    async with AsyncSessionLocal.begin() as db:
        exists = await db.scalar(select(Course.id).where(Course.owner_id == owner, Course.title == TITLE))
        if exists:
            print(exists)
            return
        if await db.get(User, owner) is None:
            db.add(User(id=owner, email=f"rgb-{owner}@eduagent.local", display_name="EduAgent Demo"))
            await db.flush()
        course = Course(id=uuid4(), owner_id=owner, title=TITLE,
                        description="体验讲解、通道混色、独立复答和两阶段项目。")
        db.add(course)
    chapter = str(uuid4())
    version = uuid4()
    created = []
    paragraphs = [
        ("RGB 像素把红、绿、蓝三路光的强度写成一个有顺序的三元组。常见的八位通道使用零到二百五十五。"
        "零表示关闭该通道，二百五十五表示该通道全亮。对照幻灯片，黄色的 RGB 是 (255, 255, 0)："
        "红光和绿光都亮，蓝光关闭。注意这些数字按颜色排列，所以交换红绿位置可能得到不同的颜色。"),
        ("目标橙色的 RGB 是 (255, 165, 0)。先把初始黄色与目标逐项比较，红色和蓝色无需改变，"
        "绿色从 255 降到 165，减少 90。这个操作降低绿光贡献，同时保留红光，结果向红色方向移动。"
        "可用右侧笔记跳到这段，试着在练习里只动绿色滑块，观察颜色预览如何变化。"),
        ("你还可以用两个极端检验理解。把绿色恢复到 255 就得到黄色，把它降到 0 会得到纯红色，"
        "165 则在两者之间。蓝光始终是 0。实验里请先预测，再观察。结束后用新的三元组独立回答复答题，"
        "把知道颜色名称和能根据数字解释变化这两件事对应起来。"),
    ]
    text_fields = [
        ("从黄色变成橙色", 36, 64, 34),
        ("黄色 = RGB (255, 255, 0)", 130, 54, 28),
        ("保持红光 255 和蓝光 0，绿色减 90", 246, 65, 28),
        ("橙色 = RGB (255, 165, 0)", 376, 65, 28),
    ]

    def scene(kind, title, payload):
        created.append({"id": str(uuid4()), "chapter_id": chapter, "order_no": len(created) + 1,
                        "type": kind, "title": title, "payload": payload})

    def quiz(title, stem, options, answer, phase, explanation):
        scene("quiz", title, {"feedback_policy": {"learning_phase": phase}, "questions": [{
            "id": str(uuid4()), "type": "single_choice", "stem": stem, "options": options, "answer": answer,
            "rubric": {"explanation": explanation},
        }]})

    scene("slide", "从黄色变成橙色", {"narration": "\n\n".join(paragraphs),
          "elements": [{"id": str(uuid4()), "type": "text", "x": 55, "y": y, "width": 850,
                        "height": height, "fontSize": size, "text": text}
                       for text, y, height, size in text_fields]})
    quiz("RGB 初次测验", "从黄色变成目标橙色，需要减少哪一个通道？",
         ["红色", "绿色", "蓝色"], "绿色", "independent", "绿色从 255 减少到 165，其他通道保持。")
    scene("interactive", "RGB 混色实验", {"html": "<p>RGB</p>",
          "initial_state": {"red": 255, "green": 255, "blue": 0},
          "state_contract": {"activity": "rgb", "goal": {"red": 255, "green": 165, "blue": 0}}})
    scene("discussion", "如何验证混色预测", {"topic": "降低绿色通道与提高红色通道，哪一种能准确把黄色调成目标橙色？"})
    quiz("RGB 独立复答", "给定像素 (240, 200, 10)，保持红蓝通道，绿色减少 60 后的新值是什么？",
         ["(180, 200, 10)", "(240, 140, 10)", "(240, 260, 10)"], "(240, 140, 10)", "retest",
         "只将绿色 200 减 60，红色 240 和蓝色 10 保持。")
    scene("pbl", "RGB 项目工作区", {"goal": "提交混色方案并验证目标像素。", "rubric": {"runtime": "eduagent-rgb"}})
    doc = CourseDocument.model_validate({
        "course_metadata": {"course_id": str(course.id), "version_id": str(version), "title": TITLE,
                            "description": course.description, "version_no": 1, "state": "draft"},
        "curriculum": {"chapters": [{"id": chapter, "title": "RGB 三通道", "order_no": 1}],
                       "concepts": [{"id": chapter, "title": "RGB 三通道", "objective": "根据通道值预测混色结果"}]},
        "scenes": created,
        "agent_roster": [{"role": role} for role in ("manager", "teacher", "ta", "classmate")],
        "evidence_manifest": [],
    })
    await save_document(doc, owner, content_locale="zh-CN")
    print(f"Course {course.id} draft {version}")


async def main():
    try:
        await seed()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
