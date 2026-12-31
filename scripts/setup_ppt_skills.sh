#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
python=python3
if [[ -x .venv/bin/python ]]; then
    python=.venv/bin/python
fi

"$python" - <<'PY'
from services.generation_service.app.skill_prompts import (
    PAPER_SKILL_DIR, SKILLS_DIR, read_skill,
)

for path in SKILLS_DIR.glob("*/SKILL.md"):
    skill = path.parent.name
    if not read_skill(skill):
        raise SystemExit(f"Empty EduAgent skill: {skill}")
if not read_skill("classroom-explanation"):
    raise SystemExit("Missing classroom explanation guide")
for path in (
    PAPER_SKILL_DIR / "LICENSE",
):
    if not path.is_file():
        raise SystemExit(f"Missing skill resource: {path}")
print("EduAgent teaching and PPT skills ready.")
PY
