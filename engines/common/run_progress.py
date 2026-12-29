"""Structured stdout progress markers for long-running engines.

The Data Control SSE runner (backend/routers/data_ops.py) spawns engines as
subprocesses and can only see their stdout. tqdm bars describe one internal
batch, not the overall engine run. Engines therefore emit a single-line JSON
marker prefixed with PROGRESS_PREFIX whenever they start/finish a phase or a
work unit (filing window, quarter, bhavcopy batch, ...). The runner aggregates
those markers into a per-engine overall progress bar + ETA.

Keep this module dependency-free and ASCII-only (Windows cp1252 pipes).
"""

from __future__ import annotations

import json
import sys
from typing import Optional

PROGRESS_PREFIX = "@@ENGINE_PROGRESS@@"

_ALLOWED_KEYS = (
    "phase",
    "phase_index",
    "phases_total",
    "done",
    "total",
    "label",
    "unit",
    "detail",
    "pct",
    "state",
    "keep_sub",
)


def emit_progress(
    *,
    phase: Optional[str] = None,
    phase_index: Optional[int] = None,
    phases_total: Optional[int] = None,
    done: Optional[int] = None,
    total: Optional[int] = None,
    label: Optional[str] = None,
    unit: Optional[str] = None,
    detail: Optional[str] = None,
    pct: Optional[float] = None,
    state: Optional[str] = None,
    keep_sub: Optional[bool] = None,
) -> None:
    """Print one structured progress marker line and flush stdout."""
    payload = {
        "phase": phase,
        "phase_index": phase_index,
        "phases_total": phases_total,
        "done": done,
        "total": total,
        "label": label,
        "unit": unit,
        "detail": detail,
        "pct": pct,
        "state": state,
        "keep_sub": keep_sub,
    }
    clean = {k: v for k, v in payload.items() if k in _ALLOWED_KEYS and v is not None}
    print(f"{PROGRESS_PREFIX} {json.dumps(clean, ensure_ascii=True, separators=(',', ':'))}", flush=True)
