# Migration baseline — Phase 2 Engine 2: price adjustment atomic writes

Date: 2026-12-31
Engine: `engines/analytics/price_adjustment_engine.py`
Tests: `tests/test_price_adjustment_atomic.py`

## Baseline defects (audit)

- Adjusted CSV/parquet outputs written directly (`df.to_csv(output_file)`,
  `df.to_parquet(parquet_file)`) without temp+replace; partial files possible on failure.
- Sanity CSV (`SANITY_DIR`) and `adjusted_equity_validation.csv` written non-atomically.
- `adjust_all(full_rebuild=True)` ran `shutil.rmtree(ADJUSTED_EQUITY_DIR)`, deleting
  sanity files and validation report and leaving no output until recompute completed.
- Existing targeted tests: none for this engine.
