# Migration verification — Phase 3 Engine 5: participant intelligence

Date: 2026-12-31
Engine: `engines/participant/participant_intelligence_engine.py`
Tests: `tests/test_participant_intelligence_migration.py`

## Changes

- `INTELLIGENCE_DIR` uses `cfg.INTELLIGENCE_DIR`; input/output paths derive from it.
- Logger and print messages converted to ASCII; scoring logic unchanged.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 2 passed | `py -3.11 -B -m pytest tests/test_participant_intelligence_migration.py -q` |
| Config-derived paths | PASS | `test_paths_use_config_intelligence_dir` |
| ASCII-safe logger/print lines | PASS | `test_logger_and_print_lines_are_ascii_safe` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test |
