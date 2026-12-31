# Migration baseline - Phase 6 legacy cleanup

Date: 2026-12-31
Scope:
- `engines/index_intelligence_engine_v1_backup.py`
- `engines/cache_manager.py`
- `engines/fundamentals/financial_results_engine.py`
- `engines/ai/knowledge/wealth_governance.py`
- `engines/auto_classification_engine_v2.py`
- `engines/classification_engine.py`
- `engines/fundamentals/classification_engine_v4.py`
- `engines/fundamentals/screener_classification_engine.py`
- `engines/analytics/classification_refresh_engine.py`

Tests: `tests/test_classification_refresh.py`, `tests/test_financial_results_acquisition.py`, `tests/test_veda_p022_wealth.py`

## Baseline defects (audit)

- `engines/index_intelligence_engine_v1_backup.py` was a stale copy of the index
  engine left in the production tree with a hardcoded dated filename.
- `engines/cache_manager.py` was a 0-byte dead file.
- `engines/fundamentals/financial_results_engine.py` and
  `engines/ai/knowledge/wealth_governance.py` carried UTF-8 BOMs.
- Legacy classifier duplicates (`auto_classification_engine_v2`,
  `classification_engine`, `classification_engine_v4`,
  `screener_classification_engine`) had no live imports and conflicting taxonomies.
- `classification_refresh_engine.py` overwrote raw
  `data/NSE/indices/nifty_50_constituents.csv`, silently dropped fields absent from
  v4 when appending v5 rows, and assumed private `nselib.indices.index_data.conf`
  internals without failing closed.
