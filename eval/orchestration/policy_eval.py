from collections import Counter, defaultdict
from statistics import fmean


def grouped_splits(rows):
    """Keep all examples sharing a learner or a question source together."""
    indexed = {row["trace_id"]: row for row in rows if row["authorized"] and row["reviewed"]}
    links = defaultdict(list)
    for key, row in indexed.items():
        links["learner", row["learner"]].append(key)
        links["source", row["question_source"]].append(key)
    remaining = set(indexed)
    groups = []
    while remaining:
        pending = [min(remaining)]
        group = []
        while pending:
            key = pending.pop()
            if key not in remaining:
                continue
            remaining.remove(key)
            group.append(key)
            row = indexed[key]
            pending.extend(links.pop(("learner", row["learner"]), []))
            pending.extend(links.pop(("source", row["question_source"]), []))
        groups.append(group)
    target = max(1, len(indexed) // 5)
    held_out = set()
    for group in sorted(groups, key=len)[:-1]:
        held_out.update(group)
        if len(held_out) >= target:
            break
    return {key: "held_out" if key in held_out else "train" for key in indexed}


def score_trajectories(rows):
    comparisons = {
        "pedagogy": {"static": [], "history_aware": [], "learner_aware": []},
        "rag": {"without_sources": [], "retrieved_sources": []},
        "multi_agent": {"teacher_only": [], "role_router": []},
        "harness": {"restart_from_input": [], "resume_from_checkpoint": []},
    }
    for row in rows:
        state = row["state"]
        action = row["action"]
        mastery = state.get("mastery", {})
        event = state["event"]
        reference = row["reference_action"]
        correct = state.get("correct")
        history = (
            "advance" if correct else "remediate"
        ) if correct is not None else {"ask": "question", "review": "review", "advance": "advance", "debate": "debate", "end_discussion": "end_discussion"}.get(event["kind"], "explain")
        learner = "remediate" if correct is None and mastery.get("attempts", 0) and mastery["mastery"] < 0.5 and event["kind"] in ("review", "explain") else history
        for name, predicted in (("static", "explain"), ("history_aware", history), ("learner_aware", learner)):
            comparisons["pedagogy"][name].append(predicted == reference)
        sources = {item["evidence_id"] for item in action["model_input"]["evidence"]}
        citations = {item["evidence_id"] for item in action["evidence"]}
        if sources:
            comparisons["rag"]["without_sources"].append(0)
            comparisons["rag"]["retrieved_sources"].append(bool(citations) and citations <= sources)
        expected_role = {"explain": "teacher", "advance": "teacher", "remediate": "ta",
                         "question": "ta", "review": "classmate", "debate": "classmate", "end_discussion": "teacher"}.get(reference)
        comparisons["multi_agent"]["teacher_only"].append(expected_role == "teacher")
        comparisons["multi_agent"]["role_router"].append(action.get("speaker_role", row["agent"]["role"]) == expected_role)
        if row["checkpoint_count"]:
            remaining_fraction = (6 - min(6, row["checkpoint_count"])) / 6
            comparisons["harness"]["restart_from_input"].append(1.0)
            comparisons["harness"]["resume_from_checkpoint"].append(remaining_fraction)
    metrics = {"pedagogy": "reference_action_match", "rag": "valid_citation_coverage",
               "multi_agent": "reference_role_match", "harness": "recomputed_node_fraction"}
    return {key: {
        "metric": metrics[key],
        "variants": {name: {"samples": len(samples), "value": round(fmean(samples), 4) if samples else None}
                     for name, samples in variants.items()},
    } for key, variants in comparisons.items()}


# Only conversational turns can be rerouted. Grading and navigation keep their own rules.
TRAINABLE_ACTIONS = {
    "ask": {"question", "explain", "remediate"},
    "explain": {"explain", "remediate"},
    "review": {"review", "explain", "remediate"},
    "debate": {"debate"},
    "whiteboard": {"explain"},
}


def routing_bucket(event, mastery):
    level = "new" if not mastery["attempts"] else ("developing" if mastery["mastery"] < 0.5 else "established")
    return f"{event['kind']}:{level}"


def reviewed_routing_labels(row):
    action = row["decision"]["action"]
    role = row["action"].get("speaker_role") or row["agent"]["role"]
    return {field: row["correction"].get(field, original if row["accepted"] else None)
            for field, original in (("action", action), ("role", role))}


def train_reviewed_router(rows, splits, baseline):
    votes = defaultdict(Counter)
    held_out = []
    for row in rows:
        split = splits.get(row["trace_id"])
        event = row["state"]["event"]
        if not split or event["kind"] not in TRAINABLE_ACTIONS:
            continue
        labels = reviewed_routing_labels(row)
        if labels["action"] not in TRAINABLE_ACTIONS[event["kind"]] or labels["role"] not in {"teacher", "ta", "classmate"}:
            continue
        key = routing_bucket(event, row["state"]["mastery"])
        target = labels["action"], labels["role"]
        if split == "train":
            votes[key][target] += 1
        else:
            held_out.append((key, target, row["state"]))
    rules = {key: dict(zip(("action", "role"), counts.most_common(1)[0][0])) for key, counts in votes.items()}
    hits, baseline_hits = [], []
    for key, target, state in held_out:
        original = baseline(state)
        rule = rules.get(key)
        hits.append((rule["action"], rule["role"]) == target if rule else original == target)
        baseline_hits.append(original == target)
    covered = sum(key in rules for key, _, _ in held_out)
    return {"rules": rules, "train_samples": sum(sum(counts.values()) for counts in votes.values()),
            "held_out_samples": len(held_out), "covered_held_out": covered,
            "match": fmean(hits) if hits else None, "baseline_match": fmean(baseline_hits) if hits else None,
            "pilot_eligible": bool(covered and sum(hits) >= sum(baseline_hits))}
