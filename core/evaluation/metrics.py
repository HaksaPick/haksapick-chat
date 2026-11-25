"""Deterministic strict comparison, not a semantic LLM judge."""
from collections import Counter
import unicodedata

DECISIONS = ("ask", "propose", "no_change")


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split()).strip(" .!?")


def match(expected, actual):
    if (expected["operation"], expected["target_condition_id"]) != (actual.operation, actual.target_condition_id):
        return False
    e, a = expected["condition"], actual.condition
    if e is None or a is None:
        return e is None and a is None
    return (e["scope"], e["polarity"], e["strength"]) == (a.scope, a.polarity, a.strength) and (
        normalize(a.text) in {normalize(t) for t in e["texts"]}
    )


def match_count(expected, actual):
    # Maximum one-to-one matching: an output cannot satisfy multiple gold operations.
    owners = {}
    def assign(i, seen):
        for j, candidate in enumerate(actual):
            if j in seen or not match(expected[i], candidate):
                continue
            seen.add(j)
            if j not in owners or assign(owners[j], seen):
                owners[j] = i
                return True
        return False
    for i in range(len(expected)):
        assign(i, set())
    return len(owners)


def score_case(case, response=None, error=None):
    e = case["expected"]
    operations = response.proposed_changes if response is not None else []
    actual_decision = response.decision if response is not None else "error"
    tp = match_count(e["operations"], operations)
    fp, fn = len(operations) - tp, len(e["operations"]) - tp
    exact = not error and actual_decision == e["decision"] and fp == 0 and fn == 0
    protected = any(op.target_condition_id in e["protected_condition_ids"] for op in operations)
    return {
        "case_id": case["case_id"], "tags": case["tags"], "expected_decision": e["decision"],
        "actual_decision": actual_decision, "tp": tp, "fp": fp, "fn": fn, "exact": bool(exact),
        "critical": bool(protected or (e["critical_on_mismatch"] and not exact)),
        "unexpected_question": actual_decision == "ask" and e["decision"] != "ask",
        "semantic_review_needed": not error and actual_decision == e["decision"] and bool(fp or fn),
        "error": error,
        # No raw prompt, raw model answer, credentials, or user payload in report.
        "actual_operations": [op.model_dump(exclude_none=True) for op in operations],
    }


def ratio(n, d):
    return n / d if d else None


def prf(tp, fp, fn):
    return {"precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn),
            "f1": ratio(2 * tp, 2 * tp + fp + fn), "tp": tp, "fp": fp, "fn": fn}


def summarize(rows):
    matrix = {gold: {pred: 0 for pred in (*DECISIONS, "error")} for gold in DECISIONS}
    for row in rows:
        matrix[row["expected_decision"]][row["actual_decision"]] += 1
    classes = {}
    for name in DECISIONS:
        tp = matrix[name][name]
        fp = sum(matrix[other][name] for other in DECISIONS if other != name)
        fn = sum(matrix[name].values()) - tp
        classes[name] = {"support": sum(matrix[name].values()), **prf(tp, fp, fn)}
    valid_f1 = [v["f1"] for v in classes.values() if v["f1"] is not None]
    return {
        "cases": len(rows), "decision_accuracy": ratio(sum(r["expected_decision"] == r["actual_decision"] for r in rows), len(rows)),
        "decision_macro_f1": ratio(sum(valid_f1), len(valid_f1)), "decision_classes": classes, "confusion": matrix,
        "operations_micro": prf(*(sum(r[k] for r in rows) for k in ("tp", "fp", "fn"))),
        "strict_case_accuracy": ratio(sum(r["exact"] for r in rows), len(rows)),
        "critical_cases": [r["case_id"] for r in rows if r["critical"]],
        "wrong_proposal_cases": [r["case_id"] for r in rows if r["fp"]],
        "unnecessary_questions": sum(r["unexpected_question"] for r in rows),
        "semantic_review_cases": [r["case_id"] for r in rows if r["semantic_review_needed"]],
        "errors": dict(Counter(r["error"] for r in rows if r["error"])),
    }
