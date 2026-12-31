# Migration baseline — Phase 2 Engine 3: stock history builder

Date: 2026-12-31
Engine: `engines/acquisition/stock_history_builder.py`
Tests: `tests/test_stock_history_builder_migration.py`

## Baseline defects (audit)

- `CA_LOOKUP` loaded once at import time; long-lived processes used stale corporate-action info.
- Incremental filter fell back to mtime for non-standard filenames (could re-ingest sanity/aux files).
- Manifest not advanced when pending files yielded no usable symbols (re-read every run).
- `--full` unlinked all existing symbol parquet files up front (cache empty on failure) and then
  merged new rows with existing files, so stale rows could survive a "full" rebuild.
- Full rebuild did not remove cache files for symbols no longer present in source.
