from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from engines.common.guardrails import scan_hardcoded_credentials


def test_env_file_is_ignored_by_git(project_root):
    gitignore = (project_root / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in gitignore
    assert "/data/*" in gitignore
    assert "data/veda/research/astrology/**" in gitignore


def test_data_guardrail_ignores_market_and_intelligence_files(project_root):
    blocked = [
        "data/intelligence/company_announcements.csv",
        "data/intelligence/kundli/AAREYDRUGS_kundli.json",
        "data/intelligence/rag_knowledge/faiss/faiss_ALL.index",
        "data/NSE/delivery/2026/sec_del_20261229.csv",
        "data/NSE/results/quarterly_results.csv",
        "data/NSE/corporate_actions/2026.csv",
        "data/reference/company_classification_v5.csv",
        "data/reports/DMB_2026-12-25.md",
        "data/historical/institutional/cash_market_flows_history.csv",
        "data/portfolio/broker_mcp_auth.json",
        "data/intraday/futures/RELIANCE/5m.parquet",
    ]
    allowed = [
        "data/CLAUDE.md",
        "data/.gitkeep",
        "data/veda/ontology/grahas/grahas.json",
        "data/veda/research/astrology/claims/VEDA-CLM-000001.json",
        "data/veda/rules/approved/VEDA-RUL-GRAHA-000001.json",
    ]
    for path in blocked:
        result = subprocess.run(
            ["git", "-C", str(project_root), "check-ignore", "-q", "--no-index", path],
        )
        assert result.returncode == 0, f"expected ignored: {path}"
    for path in allowed:
        result = subprocess.run(
            ["git", "-C", str(project_root), "check-ignore", "-q", "--no-index", path],
        )
        assert result.returncode != 0, f"expected trackable: {path}"


def test_data_guardrail_script_rejects_data_paths_and_allows_exceptions(project_root):
    script = project_root / "scripts" / "check_data_git_guardrail.py"
    blocked = subprocess.run(
        [sys.executable, str(script), "data/intelligence/company_announcements.csv"],
        capture_output=True, text=True,
    )
    assert blocked.returncode == 1
    assert "G-SYS-02 BLOCKED" in blocked.stdout
    allowed = subprocess.run(
        [sys.executable, str(script), "data/veda/ontology/grahas/grahas.json", "data/CLAUDE.md"],
        capture_output=True, text=True,
    )
    assert allowed.returncode == 0


def test_env_example_exists_without_live_values(project_root):
    env_example = project_root / ".env.example"
    assert env_example.exists()

    assignments = {}
    for line in env_example.read_text(encoding="utf-8").splitlines():
        if not line or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        assignments[key.strip()] = value.strip()

    assert "VEDA_RUNTIME_ENV" in assignments
    assert assignments["VEDA_RUNTIME_ENV"] == "local"
    assert assignments["VEDA_AUTH_ENABLED"] == "false"
    for key, value in assignments.items():
        if key in {"VEDA_RUNTIME_ENV", "VEDA_AUTH_ENABLED"}:
            continue
        if key == "RISK_ENGINE_MODE":
            assert value in {"legacy", "shadow", "stateless"}
            continue
        if key == "DATABASE_URL":
            assert "CHANGE_ME" in value
            continue
        assert value == ""


def test_backend_and_engines_have_no_hardcoded_credentials(project_root):
    backend_hits = scan_hardcoded_credentials(project_root / "backend")
    engine_hits = scan_hardcoded_credentials(project_root / "engines")
    assert backend_hits == []
    assert engine_hits == []
