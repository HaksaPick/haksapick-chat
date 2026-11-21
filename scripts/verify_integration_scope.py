"""Strict allowlist for files copied FROM B repo INTO main integration PR.

The integration branch must be based on the latest main; this check protects
against docs/quality/workflows from B being accidentally sent to main.
"""
from __future__ import annotations

import sys
from pathlib import PurePosixPath

ALLOW_EXACT = frozenset(("core/pyproject.toml",))
ALLOW_PREFIX_EXTENSIONS: tuple[tuple[str, frozenset[str]], ...] = (
    ("core/app/", frozenset((".py",))),
    ("core/tests/", frozenset((".py",))),
    ("frontend/src/features/chat/", frozenset((".ts", ".tsx", ".css"))),
    ("backend/src/main/java/com/haksapick/chat/", frozenset((".java",))),
    ("backend/src/test/java/com/haksapick/chat/", frozenset((".java",))),
)

def is_exportable(path: str) -> bool:
    if not path or path.startswith("/") or "\\" in path:
        return False
    parts = PurePosixPath(path).parts
    if "." in parts or ".." in parts or path.endswith("/"):
        return False
    if path in ALLOW_EXACT:
        return True
    for prefix, extensions in ALLOW_PREFIX_EXTENSIONS:
        if path.startswith(prefix) and path != prefix and PurePosixPath(path).suffix in extensions:
            return True
    return False


def main(paths: list[str]) -> int:
    if not paths:
        print("Pass file paths or pipe git diff --name-only via stdin.", file=sys.stderr)
        return 2
    disallowed = [path for path in paths if not is_exportable(path)]
    if disallowed:
        for path in disallowed:
            print(f"BLOCKED: {path}", file=sys.stderr)
        return 1
    print(f"PASS: {len(paths)} integration paths are B-only.")
    return 0


if __name__ == "__main__":
    items = sys.argv[1:] if len(sys.argv) > 1 else [
        line.strip() for line in sys.stdin if line.strip()
    ]
    raise SystemExit(main(items))
