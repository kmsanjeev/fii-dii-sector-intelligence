# Migration verification — Phase 4 Engine 1: feature engineering label maps

Date: 2026-12-31
Engine: `engines/ml/feature_engineering.py`
Tests: `tests/test_feature_engineering_maps.py`

## Changes

- `ROTATION_MAP`: added `STRONG_ACCUMULATION:4`, `PRICE_LED:3`, `NEUTRAL:2`,
  `DISTRIBUTION:0` (existing labels retained).
- `VALUATION_MAP`: added `MODERATE:1`, `UNRATED:1`, `EXPENSIVE_OR_WEAK:0`.
- `TREND_MAP`: added `STRONG_UPTREND:3`, `CONSOLIDATING:1`, `INSUFFICIENT_DATA:1`.
- `FNO_OI_MAP`: added actual OI labels (`LONG_BUILDUP:2`, `SHORT_COVERING:2`,
  `SHORT_BUILDUP:0`, `LONG_UNWINDING:0`, `FLAT:1`; legacy aliases retained).
- `_add_sector_snapshot` now selects the latest `date` row per sector (or last row if
  no date column) and warns/skips if required columns are missing.
- `_add_fno_features` deduplicates per symbol before merge.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 4 passed | `py -3.11 -B -m pytest tests/test_feature_engineering_maps.py -q` |
| All live producer labels present in maps | PASS | `test_maps_cover_live_producer_labels` |
| Ordinal ordering sensible | PASS | `test_map_ordering_is_sensible` |
| Sector snapshot latest-only, no row duplication | PASS | `test_sector_snapshot_uses_latest_row_per_sector` |
| F&O symbol dedupe + correct labels | PASS | `test_fno_features_deduplicates_symbols_and_maps_labels` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test |

## Follow-ups

- Existing trained models were fitted with the old defaulted encodings; retrain/recompute
  ML scores only after this feature-contract change is accepted.
- Model target-leakage / temporal-CV fixes (accumulation_model, bull_run_model,
  forward_return_model) remain separate Phase 4 engine migrations.
