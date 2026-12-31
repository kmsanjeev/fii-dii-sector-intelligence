# Migration baseline — Phase 1 Engine 4: backup runner target allowlist

Date: 2026-12-31
Engine: `engines/ops/backup_runner.py`
Tests: `tests/test_backup_runner.py`

## Baseline defect

`main()` forwarded any `sys.argv[1]` directly as `-Target` to `backup.ps1`, which
runs `robocopy /MIR` against that path. A caller could point a mirror (deletion-capable)
at an arbitrary filesystem path. No allowlist, no env match, no repo containment check.
