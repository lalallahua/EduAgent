"""Recompute summaries from structured lesson artifacts. One row per completed classroom turn."""
import json
from pathlib import Path
from services.learner_service.app.evaluation import distribution


def summarize(folder):
    rows=[]
    for path in sorted(folder.glob("lesson*.json")):
        report=json.loads(path.read_text())
        if report["origin"]!="scripted":
            raise ValueError("Do not mix learners into the scripted cohort")
        rows.extend(s for s in report["steps"] if s.get("trace"))
    if not rows or len({r["trace"] for r in rows})!=len(rows):
        raise ValueError("Provide nonempty, disjoint runs")
    succeeded=[row for row in rows if row["status"]=="success"]
    debates=[row for row in succeeded if row["kind"]=="debate"]
    def novel(r):
        lines=[s.strip() for s in r["speech"]]
        return len(lines)>=2 and len(lines)==len(set(lines))
    return {"origin":"scripted","n":len(rows),"successful":len(succeeded),
            "first_ms":distribution(row["first"] for row in succeeded),
            "elapsed_ms":distribution(row["elapsed"] for row in succeeded),
            "tokens":distribution(row["usage"].get("tokens") for row in succeeded),
            "by_task":{name:distribution(row["elapsed"] for row in succeeded
                      if (row.get("response_source") or row["reason"])==name)
                      for name in sorted({row.get("response_source") or row["reason"] for row in succeeded})},
            "debates":len(debates),"distinct_replies":sum(map(novel,debates)),
            "moderated":sum("moderate" in row["steps"] for row in debates),
            "three_speakers":sum(len(row["speech"])==3 for row in debates)}


if __name__=="__main__":
    folder=Path("artifacts/rise")
    print(json.dumps(summarize(folder),indent=2))
