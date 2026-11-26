"""Collect non-sensitive CI outcomes and JUnit counts; never copy test output."""
import argparse
import json
import os
from pathlib import Path
import xml.etree.ElementTree as ET

OUTCOMES = {"success", "failure", "cancelled", "skipped", "unknown"}


def junit_counts(paths):
    counts = dict(tests=0, failures=0, errors=0, skipped=0)
    files = 0
    invalid = 0
    for path in sorted(set(paths)):
        try:
            root = ET.parse(path).getroot()
            # Count individual cases once, never include names or assertion text.
            cases = list(root.iter("testcase"))
            if not cases:
                raise ValueError("no_cases")
            for case in cases:
                counts["tests"] += 1
                for key, tag in (("failures", "failure"), ("errors", "error"), ("skipped", "skipped")):
                    counts[key] += int(case.find(tag) is not None)
            files += 1
        except (OSError, ET.ParseError, ValueError):
            invalid += 1
    return {"files": files, "invalid_files": invalid, **counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", choices=("policy", "core", "backend", "frontend", "b-core", "transfer"), required=True)
    parser.add_argument("--junit", nargs="*", type=Path, default=[])
    args = parser.parse_args()
    steps = {}
    for key in ("TEST_OUTCOME", "CONTRACT_OUTCOME", "FIGURE_OUTCOME", "POLICY_OUTCOME"):
        value = os.getenv(key, "unknown")
        steps[key.lower()] = value if value in OUTCOMES else "unknown"
    out = {"job": args.job, "sha": os.getenv("GITHUB_SHA"), "run_id": os.getenv("GITHUB_RUN_ID"),
           "run_attempt": os.getenv("GITHUB_RUN_ATTEMPT"), "steps": steps,
           "junit": junit_counts(args.junit)}
    path = Path("evidence-ci") / (args.job + ".json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
