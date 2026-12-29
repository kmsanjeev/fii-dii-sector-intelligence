"""G-SYS-02 data-file Git guardrail.

Blocks staging/committing generated or market data under ``data/`` except for
explicit governed exceptions (``data/CLAUDE.md``, ``data/.gitkeep`` and the
VEDA knowledge/ontology/rules/validation whitelist).

Used by the repo pre-commit hook (``.githooks/pre-commit``) and by
``tests/guardrails/test_secret_governance.py``.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ALLOWED_EXACT = frozenset({"data/CLAUDE.md", "data/.gitkeep"})
ALLOWED_PREFIXES = (
    "data/veda/research/astrology/",
    "data/veda/ontology/",
    "data/veda/localization/",
    "data/veda/rules/",
    "data/veda/validation/runtime/",
    "data/veda/validation/capabilities/",
    "data/veda/validation/foundation/p018_strength/",
)


def is_allowed_data_path(path: str) -> bool:
    normalized = str(path or "").replace("\\", "/").lstrip("./")
    if normalized in ALLOWED_EXACT:
        return True
    return normalized.startswith(ALLOWED_PREFIXES)


def is_blocked_data_path(path: str) -> bool:
    normalized = str(path or "").replace("\\", "/").lstrip("./")
    return normalized.startswith("data/") and not is_allowed_data_path(normalized)


def find_violations(paths: list[str]) -> list[str]:
    return sorted(p for p in paths if is_blocked_data_path(p))


def staged_files(repo: Path) -> list[str]:
    out = subprocess.check_output(
        ["git", "-C", str(repo), "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return [line.strip() for line in out.splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    repo = Path(__file__).resolve().parents[1]
    paths = args if args else staged_files(repo)
    violations = find_violations(paths)
    if violations:
        print("G-SYS-02 BLOCKED: data files must stay gitignored and out of Git:")
        for path in violations[:50]:
            print(f"  - {path}")
        if len(violations) > 50:
            print(f"  ... and {len(violations) - 50} more")
        print("Keep data local under data/ or use an explicit governed exception.")
        print("To bypass only for an emergency, use: git commit --no-verify")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
