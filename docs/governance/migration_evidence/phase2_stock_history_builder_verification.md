# Migration verification — Phase 2 Engine 3: stock history builder

Date: 2026-12-31
Engine: `engines/acquisition/stock_history_builder.py`
Tests: `tests/test_stock_history_builder_migration.py`

## Changes

- CA lookup refreshed at every `run()` (`global CA_LOOKUP = _load_ca_lookup()`).
- Only standard `bhavcopy_YYYYMMDD.csv[.gz]` files are selected; non-standard names
  and mtime fallback removed from incremental filtering.
- Empty-symbol pending batches now advance manifest to max pending file date and return
  success without rewriting cache.
- Full rebuild no longer pre-deletes cache; `_write_symbol_parquet(..., overwrite=True)`
  replaces each symbol file from source; obsolete symbol parquet files removed only after
  writes complete.
- Atomic temp+move writes retained; per-symbol PG sync remains best-effort with warning.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 4 passed | `py -3.11 -B -m pytest tests/test_stock_history_builder_migration.py -q` |
| Incremental standard-only + manifest | PASS | `test_incremental_processes_only_standard_new_files` |
| CA lookup refreshed per run | PASS | `test_ca_lookup_is_refreshed_each_run` |
| Manifest advances on no usable rows | PASS | `test_manifest_advances_when_pending_file_has_no_usable_rows` |
| Full rebuild replaces stale rows, removes obsolete, preserves until write | PASS | `test_full_rebuild_replaces_stale_rows_and_removes_obsolete_symbols` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test; cache parquet files remain compatible |

## Follow-ups

- Per-symbol synchronous PG sync remains inside the write loop (audit performance note);
  move to batched/async sync in a later PostgreSQL-contract migration.
