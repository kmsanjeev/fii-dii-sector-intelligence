# Migration verification - Phase 6 legacy cleanup

Date: 2026-12-31
Tests: `tests/test_classification_refresh.py` (7 passed),
`tests/test_financial_results_acquisition.py`, `tests/test_veda_p022_wealth.py`
(40 passed combined)

## Changes

- Deleted dead/legacy files with no live imports:
  - `engines/index_intelligence_engine_v1_backup.py`
  - `engines/cache_manager.py` (0 bytes)
  - `engines/auto_classification_engine_v2.py`
  - `engines/classification_engine.py`
  - `engines/fundamentals/classification_engine_v4.py`
  - `engines/fundamentals/screener_classification_engine.py`
- Stripped UTF-8 BOM bytes (preserving all other bytes) from
  `engines/fundamentals/financial_results_engine.py` and
  `engines/ai/knowledge/wealth_governance.py`.
- `classification_refresh_engine.py`:
  - NIFTY 50 snapshot now writes to derived cache path
    `data/NSE/nsecache/classification_refresh/nifty_50_constituents.csv`;
    raw `data/NSE/indices/nifty_50_constituents.csv` is never overwritten.
  - `build_classification_v5()` unions v4 and addition columns so newly introduced
    fields (e.g. `INDUSTRY_NSE`) are preserved instead of silently dropped.
  - `fetch_all_nse_constituents()` fails closed with an error entry when
    `nselib.indices.index_data.conf` is unavailable instead of crashing.
- Tests added: missing-v4-field preservation; engine writes derived NIFTY 50 and
  leaves raw file bytes untouched.

## Verification matrix

| Check | Result |
|---|---|
| Classification + financial results + wealth governance tests | PASS - 40 passed |
| Raw file immutability (NIFTY 50) | PASS - raw bytes unchanged; derived file written |
| BOM removal | PASS - no UTF-8 BOM in both files |
| Orphan/legacy deletion | PASS - zero live imports found before deletion |
| Guardrail compile / secrets / data paths | PASS - post gate clean |

Rollback: restore deleted files and revert BOM/classification engine commits from
git history.
