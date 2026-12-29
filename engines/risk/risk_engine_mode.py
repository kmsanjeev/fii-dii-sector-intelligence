"""Safe runtime mode selection for the risk-engine migration."""

from __future__ import annotations

import os
from typing import Literal


RiskEngineMode = Literal["legacy", "shadow", "stateless"]
_VALID_MODES = {"legacy", "shadow", "stateless"}


def resolve_risk_engine_mode(value: str | None = None) -> RiskEngineMode:
    """Resolve a risk mode, safely defaulting invalid values to ``legacy``."""
    raw = value if value is not None else os.getenv("RISK_ENGINE_MODE", "legacy")
    mode = raw.strip().lower()
    return mode if mode in _VALID_MODES else "legacy"  # type: ignore[return-value]


def risk_engine_mode_from_environment() -> RiskEngineMode:
    """Resolve the configured risk mode without changing production defaults."""
    return resolve_risk_engine_mode()