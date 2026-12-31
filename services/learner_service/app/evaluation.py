"""Pure calculations shared by the study API and repeatable classroom benchmarks."""
from datetime import timedelta
from math import ceil
from statistics import median


def delayed_ready(created, now):
    return now - created >= timedelta(hours=24)


def distribution(samples):
    values=sorted(x for x in samples if x is not None)
    if not values:
        return {"n":0,"p50":None,"p95":None}
    return {"n":len(values),"p50":median(values),"p95":values[ceil(.95*len(values))-1]}


def run_summary(turns):
    completed=[t for t in turns if t["status"]=="success"]
    return {"attempts":len(turns),"success":len(completed),
            "elapsed_ms":distribution(t["elapsed"] for t in completed),
            "first_ms":distribution(t["first"] for t in completed),
            "tokens":distribution(t["usage"].get("tokens") for t in completed),
            "cost":distribution(sum(c["cost"] for c in t["calls"] if c["type"]=="provider")
                                for t in completed if any(c["type"]=="provider" for c in t["calls"])
                                and all(c["cost"] is not None for c in t["calls"] if c["type"]=="provider"))}
