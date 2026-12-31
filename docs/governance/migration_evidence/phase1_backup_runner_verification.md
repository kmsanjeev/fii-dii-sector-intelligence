# Migration verification — Phase 1 Engine 4: backup runner target allowlist

Date: 2026-12-31
Engine: `engines/ops/backup_runner.py`
Tests: `tests/test_backup_runner.py`

## Changes

- Added `resolve_backup_target(argv_target, env_target, repo_root)`:
  - no CLI target -> delegates to `backup.ps1` env/default (`None`, no error)
  - explicit target must be absolute, free of wildcard/control characters, exactly match
    `FII_DII_BACKUP_TARGET` (normalised), and be outside the repository
  - invalid target returns exit code 2 before spawning PowerShell/robocopy
- `main()` uses the resolver; no shell string interpolation (arg list preserved).

## Verification matrix

| Check | Result | Evidence |
|---|---|---|
| Compile / import | PASS | guardrail `compile()` |
| Unit tests | PASS — 7 passed | `py -3.11 -B -m pytest tests/test_backup_runner.py -q` |
| No target delegates default | PASS | `test_no_cli_target_delegates_to_backup_default` |
| Explicit target requires env | PASS | `test_explicit_target_requires_configured_env` |
| Target must match env | PASS | `test_explicit_target_must_match_env` |
| Normalisation | PASS | `test_target_case_and_separator_normalisation` |
| Absolute/safe characters | PASS | `test_target_must_be_absolute_and_safe` |
| Repo-inside target rejected | PASS | `test_target_inside_repo_is_rejected` |
| Bad target exits 2 without spawn | PASS | `test_main_rejects_bad_target_without_spawning` |
| Secret scan / DB boundary / raw immutability | PASS | guardrail script |
| Rollback | PASS | revert `backup_runner.py`; no persistent state |

## Note

`backup.ps1` itself is unchanged; it already preflights drive/free space and fails
closed when the target lacks room (local D: currently ~11-12 GB free vs ~30 GB needed).
