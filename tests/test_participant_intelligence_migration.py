from __future__ import annotations

from pathlib import Path

from engines.common import config as cfg
from engines.participant import participant_intelligence_engine as pie


def test_paths_use_config_intelligence_dir():
    assert pie.INTELLIGENCE_DIR == cfg.INTELLIGENCE_DIR
    assert pie.FLOW_SCORES_FILE.parent == cfg.INTELLIGENCE_DIR
    assert pie.OUTPUT_FILE.parent == cfg.INTELLIGENCE_DIR


def test_logger_and_print_lines_are_ascii_safe():
    src = Path(pie.__file__).read_text(encoding="utf-8")
    for lineno, line in enumerate(src.splitlines(), start=1):
        if "logger." in line or "print(" in line:
            assert all(ord(ch) < 128 for ch in line), f"non-ASCII output line {lineno}: {line}"
