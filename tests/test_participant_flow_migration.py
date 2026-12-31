from __future__ import annotations

import re
from pathlib import Path

from engines.common import config as cfg
from engines.participant import participant_flow_engine as pfe


def test_paths_use_config_directories():
    assert pfe.HISTORICAL_DIR == cfg.DATA_DIR / "historical" / "institutional"
    assert pfe.INTELLIGENCE_DIR == cfg.INTELLIGENCE_DIR
    assert pfe.OUTPUT_FILE.parent == cfg.INTELLIGENCE_DIR


def test_logger_and_print_lines_are_ascii_safe():
    src = Path(pfe.__file__).read_text(encoding="utf-8")
    for lineno, line in enumerate(src.splitlines(), start=1):
        if "logger." in line or "print(" in line:
            assert all(ord(ch) < 128 for ch in line), f"non-ASCII output line {lineno}: {line}"
