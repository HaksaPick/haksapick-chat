"""Public excerpt pilot; no crawling, no API, no personal data."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

from app.notice.metadata import ScopedNotice, MetadataScope, filter_metadata
from app.schemas.dialogue import ConfirmedPreferences
from evaluation.candidate_run import RESULTS
from evaluation.retrieval_run import compare

DATA = Path(__file__).with_name("retrieval_public_excerpt_v1.json")


def load_public(split, path=DATA):
    raw = path.read_bytes()
    d = json.loads(raw)
    if (d["source"] != "public_notice_excerpt" or d["gold_status"] != "draft"
            or d["content_basis"] != "original_title_and_short_verbatim_excerpt_not_full_body"):
        raise ValueError("invalid_public_dataset")
    records = [ScopedNotice.model_validate(r) for r in d["notices"]]
    ids = {r.notice.notice_id for r in records}
    urls = {r.notice.source_url for r in records}
    if not records or len(ids) != len(records) or len(urls) != len(records) or None in urls:
        raise ValueError("invalid_public_corpus")
    if any(r.school_id != "cnu" or r.board_id not in {"geo", "general"}
           or r.notice.published_at is None for r in records):
        raise ValueError("invalid_public_metadata")
    seen = set()
    for c in d["cases"]:
        gold = c["relevant_notice_ids"]
        if (not c["case_id"] or c["case_id"] in seen or c["split"] not in {"development", "holdout"}
                or len(gold) != len(set(gold)) or not set(gold) <= ids
                or not c["rationale"].strip() or ((not gold) != (c["category"] == "no_match"))):
            raise ValueError("invalid_public_gold")
        seen.add(c["case_id"])
        ConfirmedPreferences.model_validate({"conditions": c["conditions"]})
    cases = [c for c in d["cases"] if c["split"] == split]
    if not cases or not any(c["relevant_notice_ids"] for c in cases):
        raise ValueError("empty_public_split")
    return hashlib.sha256(raw).hexdigest(), records, cases


def evaluate_public(records, cases, *, extended=False, claude_plans=None):
    scope = MetadataScope(school_ids=["cnu"])
    selected = filter_metadata(records, scope)
    if selected.excluded or selected.uncertain or len(selected.kept) != len(records):
        raise ValueError("public_scope_unexpected_loss")
    notices = [r.notice for r in selected.kept]
    return {"original": compare(notices, cases, extended=extended, claude_plans=claude_plans),
            "reversed": compare(list(reversed(notices)), cases, extended=extended, claude_plans=claude_plans)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["development", "holdout"], default="development")
    parser.add_argument("--out", required=True)
    parser.add_argument("--extended", action="store_true", help="include dictionary and TF-IDF")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", args.out):
        parser.error("invalid_output_name")
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / (args.out + ".json")
    if path.exists():
        parser.error("output_already_exists")
    digest, records, cases = load_public(args.split)
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True,
                                         stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    from app.notice.query_expansion import ALIAS_WEIGHT, DICTIONARY_REVISION
    report = {"dataset_sha256": digest, "code_commit": commit, "split": args.split,
              "source": "public_notice_excerpt", "gold_status": "draft",
              "quality_status": "pending_human_relevance_review",
              "extended": args.extended,
              "dictionary_revision": DICTIONARY_REVISION if args.extended else None,
              "alias_weight": ALIAS_WEIGHT if args.extended else None,
              **evaluate_public(records, cases, extended=args.extended)}
    with path.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"out": str(path), "summary": report["original"]["summary"]},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
