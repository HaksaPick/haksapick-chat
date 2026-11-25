"""Offline ranking/omission evaluation. Never calls an LLM or drops production candidates."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

from app.notice.candidates import rank_candidates
from app.schemas.dialogue import ConfirmedPreferences
from app.schemas.notice import NoticeInput

DATA = Path(__file__).with_name("candidate_relevance_v1.json")
CORPUS = DATA.with_name("notice_body_v1.json")
RESULTS = DATA.parent / "results"
MODES = ("input_top3", "input_top5", "rank_top3", "rank_top5",
         "literal_only", "all_candidates")


def load_cases():
    raw, corpus_raw = DATA.read_bytes(), CORPUS.read_bytes()
    data = json.loads(raw)
    if (data["source"] != "synthetic" or data["gold_status"] != "draft"
            or data["corpus"] != CORPUS.name):
        raise ValueError("invalid_candidate_dataset")
    notices = [NoticeInput.model_validate(c["notice"])
               for c in json.loads(corpus_raw)["cases"]]
    ids = {n.notice_id for n in notices}
    if not ids or len(ids) != len(notices):
        raise ValueError("invalid_candidate_corpus")
    seen = set()
    for case in data["cases"]:
        cid = case["case_id"]
        gold = case["relevant_notice_ids"]
        if (not cid or cid in seen or not gold or len(set(gold)) != len(gold)
                or not set(gold) <= ids or not case["rationale"].strip()):
            raise ValueError("invalid_candidate_gold")
        seen.add(cid)
        ConfirmedPreferences.model_validate({"conditions": case["conditions"]})
    if not seen:
        raise ValueError("empty_candidate_cases")
    return hashlib.sha256(raw).hexdigest(), hashlib.sha256(corpus_raw).hexdigest(), notices, data["cases"]


def evaluate(notices, cases):
    rows = []
    for case in cases:
        prefs = ConfirmedPreferences.model_validate({"conditions": case["conditions"]})
        gold = set(case["relevant_notice_ids"])
        ranked = rank_candidates(notices, prefs)
        ids = [n.notice_id for n in notices]
        ordered = [c.notice.notice_id for c in ranked]
        if len(ordered) != len(ids) or set(ordered) != set(ids):
            raise ValueError("candidate_lost_or_duplicated")
        selected = {
            "input_top3": ids[:3], "input_top5": ids[:5],
            "rank_top3": ordered[:3], "rank_top5": ordered[:5],
            "literal_only": [c.notice.notice_id for c in ranked if c.include_matches],
            "all_candidates": ordered,
        }
        rows.append({
            "case_id": case["case_id"],
            "relevant_notice_ids": sorted(gold),
            "ranked_notice_ids": ordered,
            "exclude_hint_ids": [c.notice.notice_id for c in ranked if c.exclude_matches],
            "modes": {key: {"hits": len(gold.intersection(value)), "selected": len(value),
                            "missed": sorted(gold.difference(value))}
                      for key, value in selected.items()},
        })
    total = sum(len(r["relevant_notice_ids"]) for r in rows)
    if not total:
        raise ValueError("empty_candidate_gold")
    summary = {}
    for mode in MODES:
        hits = sum(r["modes"][mode]["hits"] for r in rows)
        selected = sum(r["modes"][mode]["selected"] for r in rows)
        summary[mode] = {"hits": hits, "expected": total, "selected": selected,
                         "recall": hits / total,
                         "precision": hits / selected if selected else None}
    return {"cases": len(rows), "summary": summary, "rows": rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", args.out):
        parser.error("invalid_output_name")
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / (args.out + ".json")
    if path.exists():
        parser.error("output_already_exists")
    digest, corpus_digest, notices, cases = load_cases()
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True,
                                         stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    report = {"dataset_sha256": digest, "corpus_sha256": corpus_digest,
              "code_commit": commit, "gold_status": "draft",
              "quality_status": "pending_human_relevance_review",
              "original": evaluate(notices, cases),
              "reversed": evaluate(list(reversed(notices)), cases)}
    with path.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"out": str(path), "original": report["original"]["summary"],
                      "reversed": report["reversed"]["summary"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
