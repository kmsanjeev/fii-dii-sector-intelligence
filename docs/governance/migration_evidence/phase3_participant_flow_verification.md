# Migration verification — Phase 3 Engine 4: participant flow

Date: 2026-12-31
Engine: `engines/participant/participant_flow_engine.py`
Tests: `tests/test_participant_flow_migration.py`

## Changes

- `HISTORICAL_DIR` uses `cfg.DATA_DIR / "historical" / "institutional"`;
  `INTELLIGENCE_DIR` uses `cfg.INTELLIGENCE_DIR`.
- Logger and print messages converted to ASCII (`->`, `-`); no behavioural change to
  score computation.

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 2 passed | `py -3.11 -B -m pytest tests/test_participant_flow_migration.py -q` |
| Config-derived paths | PASS | `test_paths_use_config_directories` |
| ASCII-safe logger/print lines | PASS | `test_logger_and_print_lines_are_ascii_safe` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert engine + test |
