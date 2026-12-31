"""Source pages from real exports, with manually specified retrieval targets."""
import html
import re
from pathlib import Path

LABELS = {
    "sampling-white": {
        3:"Where does the point (0.5,0.5) lie relative to the four cell coordinates?",
        4:"请定位演算最近邻并列时如何选到100的步骤。",
        5:"找出第一章给100、200、150和125四个候选值的测验。",
        6:"我想做取整规则演练，哪里布置这项动手任务？",
        7:"为什么有人主张用遇半取偶替代固定选左上角？",
        8:"换成 H 矩阵，上排灰度 30 和 90 的独立题在哪？",
        10:"推导四邻点的加权和为什么等于125。",
        11:"哪张课件并排展示两种采样的结果相差多少灰度级？",
        12:"查找包括112.5这个干扰选项的四点均权题。",
        13:"Which exercise requires drawing a two-bar comparison?",
        14:"放大图像既要避免锯齿又要保留测量值，这个取舍在哪里讨论？",
        15:"查询点不在中心而在 Q=(0,0.5) 的插值题。",
    },
    "measure-mse": {
        3:"Which page defines both errors with a summation and a square root?",
        4:"请找出将原图10和20代入算出均方根误差的完整演算。",
        5:"哪道题把 MSE=20，RMSE≈4.472 列为备选答案？",
        6:"Hand calculation with a reconstructed triple of 33, 44 and 70.",
        7:"优化时处处可导和汇报时单位直观，如何选择指标？",
        8:"找原始值为 5 和 25 的复答题。",
        10:"原图支路为什么保持不变，合并时如何对齐下标？",
        11:"图表中第二个像素的平方偏差是第一个的几倍？",
        12:"关于两个分支应该先求差还是先合并的选择题。",
        13:"Recreate the four-node pipeline and predict new values in an exercise.",
        14:"改用 MAE 能否防止单个像素主导损失？",
        15:"重建结果为33和46的双支路独立题。",
    },
}


def lesson_cases():
    root = Path(__file__).resolve().parents[2] / "artifacts/interface"
    for name, labels in LABELS.items():
        source = (root / (name+".html")).read_text(encoding="utf-8")
        pages = re.findall("<section.*?</section>", source, re.S)
        for page, question in labels.items():
            body = html.unescape(re.sub("<.*?>", " ", pages[page-1]))
            yield " ".join(body.split()), question, f"{name}#{page}"
