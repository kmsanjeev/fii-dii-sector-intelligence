# Migration baseline — Phase 4 Engine 1: feature engineering label maps

Date: 2026-12-31
Engine: `engines/ml/feature_engineering.py`
Tests: `tests/test_feature_engineering_maps.py`

## Baseline defects (audit, verified against live outputs)

- `FNO_OI_MAP` expected `BULLISH/NEUTRAL/BEARISH` while producer emits
  `LONG_BUILDUP`, `SHORT_BUILDUP`, `LONG_UNWINDING`, `SHORT_COVERING`, `NEUTRAL`
  (live CSV had 169 LONG_UNWINDING, 54 SHORT_COVERING) -> all encoded as default 1.
- `ROTATION_MAP` missed current labels `NEUTRAL`, `STRONG_ACCUMULATION`, `PRICE_LED`,
  `DISTRIBUTION` (live file had 21 NEUTRAL, 3 EARLY_ROTATION, 1 each of others).
- `VALUATION_MAP` missed `MODERATE`, `EXPENSIVE_OR_WEAK`, `UNRATED`.
- `TREND_MAP` missed `STRONG_UPTREND`, `CONSOLIDATING`, `INSUFFICIENT_DATA`.
- `_add_sector_snapshot` merged all historical sector rows without selecting latest date
  per sector; F&O merge could duplicate symbols if multiple rows per symbol existed.
