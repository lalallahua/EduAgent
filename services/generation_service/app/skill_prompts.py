from pathlib import Path

PPT_SKILL = "eduagent-ppt"
PAPER_PPT_SKILL = "eduagent-paper-ppt"
PPT_NARRATION_SKILL = "ppt-narration"
PPT_OUTPUT_BUDGETS = (6500, 8000)
SKILLS_DIR = Path(__file__).resolve().parents[3] / "skills"
PAPER_SKILL_DIR = SKILLS_DIR / PAPER_PPT_SKILL


def ppt_skill(mode: str) -> str:
    return PAPER_PPT_SKILL if mode == "paper" else PPT_SKILL


def read_skill(skill: str) -> str:
    guide = (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8")
    body = guide.split("---", 2)[2].strip()
    if skill == PAPER_PPT_SKILL:
        style = PAPER_SKILL_DIR / "design_spec.md"
        body += "\n\n" + style.read_text(encoding="utf-8").split("---", 2)[2].strip()
    return body


def design_guides(request, phase):
    names = ["composition"]
    if phase == "draft":
        names += ["visual","reasoning"]
        if request.get("use_materials") or request.get("ppt_mode")=="paper":
            names.append("evidence")
        if request.get("ppt_theme") or request.get("ppt_layouts"):
            names.append("style")
    paths = [f"eduagent-ppt/references/{name}.md" for name in names]
    return paths, "\n".join((SKILLS_DIR / path).read_text("utf-8") for path in paths)
