from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

from scripts import check_migration_guardrails as mg


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_scope_blocks_unrelated_engine_and_allows_tests_docs_and_allow():
    errors = mg.check_scope(
        "engines/analytics/price_adjustment_engine.py",
        [
            "engines/analytics/price_adjustment_engine.py",
            "tests/test_price_adjustment.py",
            "docs/governance/MIGRATION_LEDGER.csv",
            "engines/ai/chatbot/chat_engine.py",
        ],
    )
    assert any("SCOPE:" in e and "chat_engine.py" in e for e in errors)
    assert len(errors) == 1

    allowed = mg.check_scope(
        "engines/analytics/price_adjustment_engine.py",
        ["backend/routers/charts.py"],
        allow=["backend/routers/charts.py"],
    )
    assert allowed == []


def test_data_paths_are_blocked():
    errors = mg.check_data_paths(["data/intelligence/company_announcements.csv", "engines/x.py"])
    assert len(errors) == 1
    assert errors[0].startswith("DATA_IN_GIT:")


def test_secret_scan_returns_kind_not_value():
    text = (
        'API_KEY = "' + "sk-" + "abcdefghijklmnopqrstuvwx123456" + '"\n'
        'password = "' + "supersecretvalue" + '"\n'
    )
    hits = mg.scan_secrets_text(text)
    assert (1, "OPENAI_STYLE_KEY") in hits or (1, "ASSIGNED_CREDENTIAL") in hits
    assert any(lineno == 2 and kind == "ASSIGNED_CREDENTIAL" for lineno, kind in hits)
    assert "supersecretvalue" not in repr(hits)
    assert "abcdefghijklmnopqrstuvwx" not in repr(hits)


def test_public_oauth_url_is_not_a_secret():
    text = 'DHAN_OAUTH_TOKEN = "https://mcp.dhan.co/token"\n'
    assert mg.scan_secrets_text(text) == []


def test_code_scan_blocks_major_forbidden_patterns():
    host = "127.0.0." + "1"
    port = "543" + "2"
    text = "\n".join([
        'SOURCE = "' + "D:" + "\\\\Projects\\\\NSE Data" + '"',
        "value = ev" + "al(user_input)",
        'DATABASE_URL = "post' + 'gresql://user:pw@' + host + ":" + port + "/veda",
        'cfg = "bitsonline-" + "redis"',
        'out = ' + "NSE_EQUITY_" + 'BHAVCOPY_DIR / "x.csv"; out.unlink()',
        "data = pick" + "le.load(handle)",
        'print("\u2192 done")',
    ])
    errors, warnings = mg.scan_code_text(text)
    kinds = {kind for _, kind in errors}
    assert kinds >= {
        "HARDCODED_DRIVE_PATH",
        "EVAL_EXEC",
        "DB_BOUNDARY_5432_OR_REDIS",
        "RAW_WRITE_SUSPECT",
    }
    warn_kinds = {kind for _, kind in warnings}
    assert "PICKLE_LOAD_UNSAFE_IF_TAMPERED" in warn_kinds
    assert "NON_ASCII_PRINT_CP1252_RISK" in warn_kinds


def test_check_file_blocks_bom_and_syntax_and_accepts_clean(tmp_path):
    repo = tmp_path
    bom = repo / "engines" / "bom_engine.py"
    bom.parent.mkdir(parents=True)
    bom.write_bytes(b"\xef\xbb\xbfx = 1\n")
    errs, _ = mg.check_file(repo, "engines/bom_engine.py")
    assert any(e.startswith("UTF8_BOM:") for e in errs)

    bad = _write(repo / "engines" / "syntax_engine.py", "def broken(:\n    pass\n")
    errs, _ = mg.check_file(repo, "engines/syntax_engine.py")
    assert any(e.startswith("SYNTAX:") for e in errs)

    clean = _write(repo / "engines" / "clean_engine.py", "x = 1\n")
    errs, warns = mg.check_file(repo, "engines/clean_engine.py")
    assert errs == [] and warns == []


def test_safety_critical_requires_ack(tmp_path):
    repo = tmp_path
    _write(repo / "engines/execution/order_manager.py", "x = 1\n")
    base = [
        "--repo", str(repo),
        "--engine", "engines/execution/order_manager.py",
        "--paths", "engines/execution/order_manager.py",
    ]
    parser = mg.build_parser()
    result = mg.evaluate(parser.parse_args(base))
    assert any(e.startswith("SAFETY_ACK_REQUIRED:") for e in result["errors"])

    result_ack = mg.evaluate(parser.parse_args(base + ["--ack-safety"]))
    assert result_ack["ok"] is True


def test_ledger_validation_post_gate(tmp_path):
    ledger = tmp_path / "MIGRATION_LEDGER.csv"
    with ledger.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(mg.LEDGER_FIELDS))
        writer.writeheader()
        writer.writerow({
            "engine": "engines/analytics/price_adjustment_engine.py",
            "phase": "2",
            "wave": "data-foundation",
            "status": "VERIFIED",
            "flag": "ENGINE_PRICE_ADJUSTMENT_V2",
            "baseline_evidence": "artifacts/baseline.json",
            "verification_evidence": "artifacts/parity.json",
            "rollback_evidence": "artifacts/rollback.log",
            "commit": "",
            "migrated_on": "2026-12-31",
            "notes": "",
        })
    errors, warnings = mg.validate_ledger(
        "engines/analytics/price_adjustment_engine.py", "post", ledger
    )
    assert errors == [] and warnings == []

    # Missing rollback evidence blocks the post gate.
    with ledger.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(mg.LEDGER_FIELDS))
        writer.writeheader()
        writer.writerow({
            "engine": "engines/analytics/price_adjustment_engine.py",
            "phase": "2", "wave": "", "status": "IN_PROGRESS", "flag": "X",
            "baseline_evidence": "a", "verification_evidence": "", "rollback_evidence": "",
            "commit": "", "migrated_on": "", "notes": "",
        })
    errors, _ = mg.validate_ledger(
        "engines/analytics/price_adjustment_engine.py", "post", ledger
    )
    assert any(e.startswith("LEDGER_STATUS:") for e in errors)
    assert any("verification_evidence" in e for e in errors)
    assert any("rollback_evidence" in e for e in errors)

    # Pre gate only warns when the row is absent.
    errors, warnings = mg.validate_ledger("engines/other.py", "pre", ledger)
    assert errors == [] and any(w.startswith("LEDGER_ROW:") for w in warnings)


def test_cli_pass_block_and_post_gate(tmp_path, project_root):
    script = project_root / "scripts" / "check_migration_guardrails.py"
    repo = tmp_path
    _write(repo / "engines/analytics/price_adjustment_engine.py", "VALUE = 1\n")
    _write(repo / "tests/test_tiny_ok.py", "def test_ok():\n    assert True\n")

    # Pass: engine-only change, JSON output.
    proc = subprocess.run(
        [sys.executable, str(script), "--repo", str(repo),
         "--engine", "engines/analytics/price_adjustment_engine.py",
         "--paths", "engines/analytics/price_adjustment_engine.py", "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is True and data["errors"] == []

    # Block: data file in changes.
    proc = subprocess.run(
        [sys.executable, str(script), "--repo", str(repo),
         "--paths", "engines/analytics/price_adjustment_engine.py",
         "data/intelligence/company_announcements.csv", "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode == 1
    data = json.loads(proc.stdout)
    assert any(e.startswith("DATA_IN_GIT:") for e in data["errors"])

    # Post gate: VERIFIED ledger + evidence + passing test.
    with (repo / "MIGRATION_LEDGER.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(mg.LEDGER_FIELDS))
        writer.writeheader()
        writer.writerow({
            "engine": "engines/analytics/price_adjustment_engine.py",
            "phase": "2", "wave": "data-foundation", "status": "VERIFIED",
            "flag": "ENGINE_PRICE_ADJUSTMENT_V2",
            "baseline_evidence": "baseline.json",
            "verification_evidence": "parity.json",
            "rollback_evidence": "rollback.log",
            "commit": "", "migrated_on": "2026-12-31", "notes": "",
        })
    proc = subprocess.run(
        [sys.executable, str(script), "--repo", str(repo),
         "--engine", "engines/analytics/price_adjustment_engine.py",
         "--phase", "post",
         "--ledger", str(repo / "MIGRATION_LEDGER.csv"),
         "--tests", "tests/test_tiny_ok.py",
         "--paths", "engines/analytics/price_adjustment_engine.py", "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is True and data["tests_ok"] is True
