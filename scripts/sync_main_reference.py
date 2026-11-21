"""Fetch main project and refresh ONLY selected UI integration references.

This deliberately does NOT merge histories or copy C's docs/CI into B sources.
Run in a Git checkout of haksapick-chat (after adding 'upstream' remote).
"""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN_REPO = "HaksaPick/haksapick"
LOCAL_REFERENCE = ROOT / ".local-reference" / "haksapick"

# Exact file allowlist. No docs/, quality/, workflow, or notice implementation.
REFERENCE_PATHS = (
    "frontend/src/App.tsx",
    "frontend/src/pages/PreferencesPage.tsx",
    "frontend/src/components/common.tsx",
    "frontend/src/display.ts",
    "frontend/src/styles.css",
    "frontend/src/types.ts",
    "frontend/src/guestSession.ts",
    "frontend/src/responseAdapter.ts",
)

def git(*args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(ROOT), *args], stderr=subprocess.PIPE)

def main() -> None:
    url = git("remote", "get-url", "upstream").decode().strip()
    allowed = (
        f"https://github.com/{MAIN_REPO}.git",
        f"https://github.com/{MAIN_REPO}",
        f"git@github.com:{MAIN_REPO}.git",
    )
    if url not in allowed:
        raise SystemExit("upstream remote must be the canonical HaksaPick/haksapick repository")

    git("fetch", "--no-tags", "upstream", "main")
    commit = git("rev-parse", "FETCH_HEAD").decode().strip()
    for relative in REFERENCE_PATHS:
        contents = git("show", f"{commit}:{relative}")
        target = LOCAL_REFERENCE / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(contents)
    print(f"Updated {len(REFERENCE_PATHS)} reference files from {commit[:12]}")
    print(f"Files are git-ignored under {LOCAL_REFERENCE.relative_to(ROOT)}/")
    print("No main-repository docs, CI, tests, or other parts were imported.")

if __name__ == "__main__":
    main()
