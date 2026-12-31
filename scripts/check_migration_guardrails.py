"""Migration guardrails gate for engine-by-engine migrations.

Enforces the rules documented in ``docs/governance/MIGRATION_GUARDRAILS.md``:

* single-engine change scope per commit (when ``--engine`` is supplied)
* no data files in Git (delegates to G-SYS-02 rules)
* no hardcoded secrets, drive-letter paths, BOMs, eval/exec, or DB port 5432 use
* raw-data directories are never written by changed code
* execution/broker safety-critical files require explicit ``--ack-safety``
* changed Python files compile under Python 3.11
* post-migration gate requires a complete VERIFIED ledger row and passing tests

Usage examples::

    py -3.11 -B scripts/check_migration_guardrails.py --staged
    py -3.11 -B scripts/check_migration_guardrails.py --engine engines/analytics/price_adjustment_engine.py
    py -3.11 -B scripts/check_migration_guardrails.py --engine engines/analytics/price_adjustment_engine.py --phase post --tests tests/test_price_adjustment.py --json

Exit codes: 0 = pass (warnings allowed), 1 = blocked, 2 = usage error.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable

CODE_SUFFIXES = {
    ".py", ".js", ".ts", ".tsx", ".ps1", ".sh", ".bat",
    ".yml", ".yaml", ".toml", ".ini", ".cfg",
}
SCAN_SUFFIXES = CODE_SUFFIXES | {".json", ".txt"}
RAW_TOKENS = re.compile(
    r"(?:NSE[/\\](?:bhavcopy|equity_master|corporate_actions|indices)"
    r"|NSE_EQUITY_BHAVCOPY_DIR|NSE_FNO_BHAVCOPY_DIR"
    r"|CORPORATE_ACTIONS_DIR|EQUITY_MASTER_DIR|RESULTS_DIR|SHAREHOLDING_DIR)",
    re.IGNORECASE,
)
WRITE_OPS = re.compile(
    r"(?:\.to_csv\s*\(|\.to_parquet\s*\(|\.write_text\s*\(|\.write_bytes\s*\("
    r"|\.unlink\s*\(|shutil\.rmtree\s*\(|\brmtree\s*\(|"
    r"\bopen\s*\([^)]*['\"][wax][+b]?['\"])",
)
DRIVE_PATH = re.compile(r"['\"][A-Za-z]:[\\/][^'\"]*['\"]")
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ASSIGNED_CREDENTIAL", re.compile(
        r"(?i)(password|passwd|token|secret|api_key|apikey|credential)\s*=\s*['\"][\w\-.]{8,}['\"]"
    )),
    ("BOT_TOKEN", re.compile(r"(?i)bot_token\s*=\s*['\"][\d:a-zA-Z\-_]{20,}['\"]")),
    ("OPENAI_STYLE_KEY", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}")),
    ("GITHUB_TOKEN", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}")),
    ("GOOGLE_API_KEY", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}")),
    ("SLACK_TOKEN", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}")),
    ("AWS_ACCESS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("PRIVATE_KEY_BLOCK", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)
_DB_PORT = "543" + "2"
DB_BOUNDARY = re.compile(
    r"(?:(?:127\.0\.0\.1|localhost|host)[^\n]{0,60}\b" + _DB_PORT + r"\b"
    r"|\b" + _DB_PORT + r"\b[^\n]{0,40}(?:postgres|psycopg|dsn|database_url)"
    r"|bitsonline" r"-redis)",
    re.IGNORECASE,
)
SAFETY_CRITICAL_FILES = {
    "backend/routers/execution.py",
    "engines/execution/order_manager.py",
    "engines/execution/dhan_order_adapter.py",
    "engines/execution/risk_engine.py",
    "engines/broker/mcp_broker.py",
    "engines/broker/rest_brokers.py",
    "engines/broker/sync_engine.py",
}
LEDGER_FIELDS = (
    "engine", "phase", "wave", "status", "flag",
    "baseline_evidence", "verification_evidence", "rollback_evidence",
    "commit", "migrated_on", "notes",
)
VERIFIED_STATUSES = {"VERIFIED", "PASSED", "DONE"}
BLOCKING_LEDGER_STATUSES = {"BLOCKED"}


def normalize_path(value: str) -> str:
    return str(value or "").replace("\\", "/").lstrip("./")


def repo_relative(repo: Path, path: Path) -> str:
    try:
        return normalize_path(path.resolve().relative_to(repo.resolve()).as_posix())
    except (ValueError, OSError):
        return normalize_path(str(path))


def is_python(path: str) -> bool:
    return path.lower().endswith(".py")


def _is_data_path(path: str) -> bool:
    return normalize_path(path).startswith("data/")


def check_data_paths(paths: Iterable[str]) -> list[str]:
    errors: list[str] = []
    for path in paths:
        if _is_data_path(path):
            errors.append(
                f"DATA_IN_GIT: {path} - data files must stay local (G-SYS-02); use explicit governed docs only"
            )
    return errors


def check_scope(engine: str, paths: Iterable[str], allow: Iterable[str] = ()) -> list[str]:
    """Enforce one-engine change scope for code changes."""
    errors: list[str] = []
    if not engine:
        return errors
    engine_norm = normalize_path(engine)
    allowed = {engine_norm} | {normalize_path(a) for a in allow if a}
    for path in paths:
        norm = normalize_path(path)
        if norm in allowed:
            continue
        if norm.startswith("tests/") or norm.startswith("docs/"):
            continue
        if norm.startswith("data/"):
            continue  # handled by data-path guard
        if Path(norm).suffix.lower() in {".md", ".txt", ".rst"}:
            continue
        errors.append(
            f"SCOPE: {norm} is outside the single-engine migration scope for {engine_norm} "
            f"(allowed: engine file, tests/, docs/, or --allow <file>)"
        )
    return errors


def scan_secrets_text(text: str) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if "https://" in line or "http://" in line:
            # Public OAuth/token endpoints are not secrets.
            if not any(p.search(line) for _, p in SECRET_PATTERNS[2:]):
                continue
        for kind, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                hits.append((lineno, kind))
                break
    return hits


def scan_code_text(text: str) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """Return (errors, warnings) found in a Python source text (without BOM check)."""
    errors: list[tuple[int, str]] = []
    warnings: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if DRIVE_PATH.search(line):
            errors.append((lineno, "HARDCODED_DRIVE_PATH"))
        if re.search(r"\b(?:eval|exec)\s*\(", line):
            errors.append((lineno, "EVAL_EXEC"))
        if DB_BOUNDARY.search(line):
            errors.append((lineno, "DB_BOUNDARY_5432_OR_REDIS"))
        if RAW_TOKENS.search(line) and WRITE_OPS.search(line):
            errors.append((lineno, "RAW_WRITE_SUSPECT"))
        if re.search(r"\bpickle\.load(?:s)?\s*\(", line):
            warnings.append((lineno, "PICKLE_LOAD_UNSAFE_IF_TAMPERED"))
        if "print(" in line and any(ord(ch) > 127 for ch in line):
            warnings.append((lineno, "NON_ASCII_PRINT_CP1252_RISK"))
    return errors, warnings


def check_file(repo: Path, path: str) -> tuple[list[str], list[str]]:
    """Run secrets/code/compile checks on one existing file."""
    errors: list[str] = []
    warnings: list[str] = []
    full = repo / path
    if not full.exists() or not full.is_file():
        return errors, warnings
    suffix = full.suffix.lower()
    if suffix not in SCAN_SUFFIXES:
        return errors, warnings
    raw = full.read_bytes()
    if suffix == ".py" and raw.startswith(b"\xef\xbb\xbf"):
        errors.append(f"UTF8_BOM: {path}:1 - strip the BOM before editing")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        errors.append(f"ENCODING: {path} - not valid UTF-8")
        return errors, warnings
    for lineno, kind in scan_secrets_text(text):
        errors.append(f"SECRET: {path}:{lineno}:{kind}")
    if suffix == ".py":
        code_errors, code_warnings = scan_code_text(text)
        for lineno, kind in code_errors:
            errors.append(f"{kind}: {path}:{lineno}")
        for lineno, kind in code_warnings:
            warnings.append(f"{kind}: {path}:{lineno}")
        try:
            compile(text, str(full), "exec")
        except SyntaxError as exc:
            errors.append(f"SYNTAX: {path}:{exc.lineno}: {exc.msg}")
    return errors, warnings


def read_ledger(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return [dict(row) for row in csv.DictReader(fh)]


def validate_ledger(engine: str, phase: str, ledger_path: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    engine_norm = normalize_path(engine)
    rows = read_ledger(ledger_path)
    if not ledger_path.exists():
        msg = f"LEDGER_MISSING: {ledger_path} does not exist"
        (errors if phase == "post" else warnings).append(msg)
        return errors, warnings
    matches = [r for r in rows if normalize_path(r.get("engine", "")) == engine_norm]
    if not matches:
        msg = f"LEDGER_ROW: no row for {engine_norm} in {ledger_path}"
        (errors if phase == "post" else warnings).append(msg)
        return errors, warnings
    row = matches[-1]
    status = str(row.get("status", "")).strip().upper()
    if status in BLOCKING_LEDGER_STATUSES:
        errors.append(f"LEDGER_BLOCKED: {engine_norm} status is BLOCKED")
    if phase == "post":
        if status not in VERIFIED_STATUSES:
            errors.append(f"LEDGER_STATUS: {engine_norm} status={status or 'EMPTY'} (need VERIFIED/PASSED/DONE)")
        for field in ("flag", "baseline_evidence", "verification_evidence", "rollback_evidence"):
            if not str(row.get(field, "")).strip():
                errors.append(f"LEDGER_FIELD: {engine_norm} missing {field}")
    return errors, warnings


def collect_changed_paths(repo: Path, staged: bool = False) -> list[str]:
    try:
        if staged:
            out = subprocess.check_output(
                ["git", "-C", str(repo), "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
                text=True, encoding="utf-8", errors="replace",
            )
        else:
            out = subprocess.check_output(
                ["git", "-C", str(repo), "diff", "--name-only", "--diff-filter=ACMR", "HEAD"],
                text=True, encoding="utf-8", errors="replace",
            )
            untracked = subprocess.check_output(
                ["git", "-C", str(repo), "ls-files", "--others", "--exclude-standard"],
                text=True, encoding="utf-8", errors="replace",
            )
            out = out + "\n" + untracked
    except (OSError, subprocess.CalledProcessError):
        return []
    return sorted({normalize_path(line.strip()) for line in out.splitlines() if line.strip()})


def run_tests(repo: Path, tests: list[str]) -> tuple[bool, str]:
    if not tests:
        return True, ""
    for t in tests:
        if not (repo / t).exists():
            return False, f"test path not found: {t}"
    cmd = [sys.executable, "-B", "-m", "pytest", *tests, "-q", "--no-header", "-p", "no:cacheprovider"]
    proc = subprocess.run(cmd, cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = (proc.stdout or "")[-1200:] + (proc.stderr or "")[-600:]
    return proc.returncode == 0, tail


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Migration guardrails gate")
    p.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    p.add_argument("--engine", default="", help="Engine file being migrated (enables single-engine scope)")
    p.add_argument("--allow", action="append", default=[], help="Extra code file allowed in this migration commit")
    p.add_argument("--paths", nargs="*", default=None, help="Explicit paths (default: git changed files)")
    p.add_argument("--staged", action="store_true", help="Use staged files only (pre-commit mode)")
    p.add_argument("--phase", choices=("pre", "post"), default=None)
    p.add_argument("--ledger", default="docs/governance/MIGRATION_LEDGER.csv")
    p.add_argument("--tests", nargs="*", default=[], help="Targeted tests to run")
    p.add_argument("--ack-safety", action="store_true", help="Acknowledge safety-critical execution/broker change")
    p.add_argument("--json", action="store_true")
    return p


def evaluate(args: argparse.Namespace) -> dict[str, Any]:
    repo = Path(args.repo).resolve()
    ledger_path = Path(args.ledger)
    if not ledger_path.is_absolute():
        ledger_path = repo / ledger_path
    if args.paths is None:
        paths = collect_changed_paths(repo, staged=args.staged)
    else:
        paths = sorted({normalize_path(x) for x in args.paths if x})
    errors: list[str] = []
    warnings: list[str] = []

    errors += check_data_paths(paths)
    if args.engine:
        errors += check_scope(args.engine, paths, allow=args.allow)
    for path in paths:
        ferr, fwarn = check_file(repo, path)
        errors += ferr
        warnings += fwarn

    safety_hits = sorted(
        normalize_path(p) for p in paths if normalize_path(p) in SAFETY_CRITICAL_FILES
    )
    if safety_hits and not args.ack_safety:
        errors.append(
            "SAFETY_ACK_REQUIRED: execution/broker safety-critical files changed "
            f"({', '.join(safety_hits)}); re-run with --ack-safety after manual review"
        )

    if args.phase:
        if not args.engine:
            errors.append("USAGE: --phase requires --engine")
        else:
            lerr, lwarn = validate_ledger(args.engine, args.phase, ledger_path)
            errors += lerr
            warnings += lwarn
        if args.phase == "post" and not args.tests:
            errors.append("POST_GATE: --tests is required for --phase post")

    tests_ok = True
    test_output = ""
    if args.tests:
        tests_ok, test_output = run_tests(repo, args.tests)
        if not tests_ok:
            errors.append("TESTS_FAILED: targeted tests did not pass")

    return {
        "ok": not errors,
        "engine": normalize_path(args.engine),
        "phase": args.phase,
        "paths": paths,
        "errors": errors,
        "warnings": warnings,
        "tests_run": list(args.tests),
        "tests_ok": tests_ok,
        "test_output_tail": test_output,
    }


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    result = evaluate(args)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        status = "PASS" if result["ok"] else "BLOCKED"
        print(f"MIGRATION GUARDRAILS: {status}")
        if result["engine"]:
            print(f"  engine: {result['engine']}")
        if result["phase"]:
            print(f"  phase:  {result['phase']}")
        print(f"  files:  {len(result['paths'])}")
        if result["errors"]:
            print("  errors:")
            for item in result["errors"]:
                print(f"    - {item}")
        if result["warnings"]:
            print("  warnings:")
            for item in result["warnings"]:
                print(f"    - {item}")
        if result["tests_run"]:
            print(f"  tests:  {'PASS' if result['tests_ok'] else 'FAIL'} ({len(result['tests_run'])})")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
