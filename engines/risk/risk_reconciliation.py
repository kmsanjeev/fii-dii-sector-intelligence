"""Deterministic comparison helpers for legacy/stateless risk migration."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Mapping

import numpy as np


@dataclass(frozen=True)
class ReconciliationResult:
    metric: str
    legacy_value: float
    stateless_value: float
    absolute_difference: float
    relative_difference: float
    tolerance: float
    status: str

    def as_dict(self) -> dict[str, float | str]:
        return asdict(self)


def compare_metric(
    metric: str,
    legacy_value: float,
    stateless_value: float,
    *,
    absolute_tolerance: float = 1e-10,
    relative_tolerance: float = 1e-6,
) -> ReconciliationResult:
    """Compare two finite scalar metrics using absolute and relative tolerances."""
    legacy = float(legacy_value)
    stateless = float(stateless_value)
    if not np.isfinite([legacy, stateless]).all():
        raise ValueError(f"{metric} values must be finite")
    difference = abs(stateless - legacy)
    scale = max(abs(legacy), abs(stateless), 1e-12)
    relative = difference / scale
    status = "MATCH" if difference <= absolute_tolerance else (
        "WITHIN_TOLERANCE" if relative <= relative_tolerance else "MATERIAL_DIFFERENCE"
    )
    return ReconciliationResult(
        metric=metric,
        legacy_value=legacy,
        stateless_value=stateless,
        absolute_difference=difference,
        relative_difference=relative,
        tolerance=max(absolute_tolerance, relative_tolerance),
        status=status,
    )


def reconcile_scalar_mapping(
    legacy: Mapping[str, float],
    stateless: Mapping[str, float],
    *,
    absolute_tolerance: float = 1e-10,
    relative_tolerance: float = 1e-6,
) -> list[ReconciliationResult]:
    """Compare matching scalar metrics and reject missing/extra metric names."""
    legacy_keys = set(legacy)
    stateless_keys = set(stateless)
    if legacy_keys != stateless_keys:
        missing = sorted(legacy_keys - stateless_keys)
        extra = sorted(stateless_keys - legacy_keys)
        raise ValueError(f"metric keys differ; missing={missing}, extra={extra}")
    return [
        compare_metric(
            metric,
            legacy[metric],
            stateless[metric],
            absolute_tolerance=absolute_tolerance,
            relative_tolerance=relative_tolerance,
        )
        for metric in sorted(legacy_keys)
    ]