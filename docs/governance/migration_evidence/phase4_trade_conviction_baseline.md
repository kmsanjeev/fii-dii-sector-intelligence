# Migration baseline — Phase 4 Engine 3: trade conviction label drift

Date: 2026-12-31
Engine: `engines/intelligence/trade_conviction_engine.py`
Tests: `tests/test_trade_conviction_migration.py`

## Baseline defects (audit, verified against live outputs)

- Sector-rotation scoring handled only `EARLY_ROTATION/LEADING/MOMENTUM/DECLINING/LAGGING`;
  producers emit `NEUTRAL`, `STRONG_ACCUMULATION`, `PRICE_LED`, `DISTRIBUTION` — most
  branches were silently skipped.
- Valuation scoring checked `EXPENSIVE` but producer emits `EXPENSIVE_OR_WEAK` (and
  `MODERATE`/`UNRATED`).
- Management check only `DECLINING`, but producer emits `WEAK`.
- Holding-trend conviction check only `STRONG_ACCUMULATION`, while producer emits
  `STRONG_PROMOTER_FII_BUY`, `STRONG_PROMOTER_BUY`, `FII_DII_ACCUMULATION`,
  `FII_ACCUMULATION`, `DII_ACCUMULATION`, `PROMOTER_SELLING`, etc.
- Sector rotation merge read all historical rows without latest-date selection (risk of
  duplicate symbol rows); F&O merge did not dedupe symbols.
