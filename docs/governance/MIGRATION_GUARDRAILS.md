# MIGRATION GUARDRAILS

Version: 1.0.0 (2026-12-31)
Scope: engine-by-engine migration (audit remediation + PostgreSQL `market` migration)
Companion tooling: `scripts/check_migration_guardrails.py`, `docs/governance/MIGRATION_LEDGER.csv`, `docs/governance/MIGRATION_CARD_TEMPLATE.md`
Extends: `docs/governance/GUARDRAILS.md` (G-D, G-A, G-S, G-P, G-I, G-F, G-TC, G-ID, G-SYS, G-PERF rules apply unchanged)

## PURPOSE

The migration changes production engines one at a time. Each engine must pass a
verification gate before the next engine starts. This document defines the
non-negotiable rules, the per-engine protocol, and the evidence required to
advance.

If a migration cannot satisfy a rule, it stops and records `BLOCKED` in the
ledger. It does not "work around" the rule.

## NON-NEGOTIABLE RULES

| ID | Rule | Blocking check |
|---|---|---|
| M-01 | **One engine per commit.** No unrelated engine, backend, or frontend edits in the same change unit. Companion files must be declared with `--allow`. | `SCOPE` error from guardrail script |
| M-02 | **Raw data is immutable.** Never write, delete, rename, backfill-edit, or cache inside `data/NSE/bhavcopy/`, `data/NSE/equity_master/`, `data/NSE/corporate_actions/`, `data/NSE/indices/`, `data/NSE/results/`, `data/NSE/shareholding/`, or other raw source directories. Read-only access only. | `RAW_WRITE_SUSPECT` + manual review |
| M-03 | **No data in Git.** Nothing under `data/` is committed except the governed G-SYS-02 exceptions. | `DATA_IN_GIT` (also `scripts/check_data_git_guardrail.py`) |
| M-04 | **PostgreSQL boundary.** Only `veda-postgres` on `127.0.0.1:5433`, database `veda` by project DSN. Never connect to or modify PostgreSQL on `5432` or `bitsonline-redis`. Credentials come from `.env`, keyring, or encrypted local stores only. | `DB_BOUNDARY_5432_OR_REDIS` + secret scan |
| M-05 | **No live or paper trading wiring** until backtest gates pass. Every strategy remains `UNCALIBRATED / PAPER ONLY`. Changes to execution/broker safety-critical files require explicit `--ack-safety` and dedicated tests. | `SAFETY_ACK_REQUIRED` |
| M-06 | **Derived data is rebuildable.** Outputs must be regenerated from source; cache is disposable; never promote a cache as source of truth. | Parity test + rebuild test |
| M-07 | **Writes are atomic and guarded.** Temp file + replace for CSV/parquet/JSON; no empty DataFrame overwrite without explicit intent; no duplicate-date append. | Tests + code review |
| M-08 | **Baseline before change.** Snapshot current output for the latest session, the 2022-01-01 migration window, and 3 stress dates (corporate action, symbol change, expiry/no-trade) before editing. | Evidence in ledger `baseline_evidence` |
| M-09 | **Parity before cutover.** New output must match baseline for keys, row counts, date coverage, and numbers (exact for OHLC/volume/turnover; <=1e-6 for derived ratios unless documented). | Verification report |
| M-10 | **Rollback proven.** The migration is behind a flag; flipping the flag off restores the baseline exactly. | Evidence in ledger `rollback_evidence` |
| M-11 | **No fabricated or estimated data presented as real.** Missing dates stay `NULL` / `OBSERVED` / quarantine; ISIN enrichment must be evidence-backed and time-bounded; unresolved ISIN rows block publish. | Data invariant tests |
| M-12 | **Idempotent re-run.** Running the engine twice produces identical output and no duplicate rows. | Re-run parity test |
| M-13 | **Clean code gate.** Changed Python compiles under `py -3.11`, has no UTF-8 BOM, no hardcoded drive paths, no `eval`/`exec`, and no non-ASCII `print()` on Windows paths. | Guardrail script |
| M-14 | **Documentation updated.** `MODULE_REGISTRY.md`, `PROJECT_MASTER_STATE.md`, `CHANGELOG.md`, and the migration ledger are updated for the engine. | Review checklist |
| M-15 | **User reviews commits.** No `git add -A`; no push without explicit request. | Review checklist |

## SAFETY-CRITICAL FILES

The guardrail script requires `--ack-safety` when any of these change:

- `backend/routers/execution.py`
- `engines/execution/order_manager.py`
- `engines/execution/dhan_order_adapter.py`
- `engines/execution/risk_engine.py`
- `engines/broker/mcp_broker.py`
- `engines/broker/rest_brokers.py`
- `engines/broker/sync_engine.py`

Additional manual rule for these files: the change must prove (a) `paper_mode`
defaults to `true`, (b) no live order path is reachable without an explicit
gate, and (c) risk checks fail closed when `portfolio_value` is missing or
zero.

## PER-ENGINE MIGRATION PROTOCOL

Each engine gets one row in `docs/governance/MIGRATION_LEDGER.csv` and a filled
copy of `docs/governance/MIGRATION_CARD_TEMPLATE.md`.

1. **Card.** Fill the engine card: inputs, outputs, schedule stage, downstream
   consumers, invariants, risk level, feature flag name.
2. **Pre gate.**
   `py -3.11 -B scripts/check_migration_guardrails.py --engine <engine.py> --phase pre`
3. **Baseline.** Capture output snapshots (keys, row counts, checksums, schema)
   for the latest session, 2022-01-01 window, and 3 stress dates. Record paths
   and hashes in the ledger `baseline_evidence`.
4. **Characterise.** Add or extend targeted tests that encode the current
   contract and the specific defect; run them to confirm the defect where
   applicable.
5. **Implement.** Change only the engine (plus declared `--allow` companions,
   tests, docs) behind `ENGINE_<NAME>_V2=1` or equivalent. No unrelated
   refactors.
6. **Verify.** Run the verification matrix below. Produce a parity report
   (old vs new) and record its location in `verification_evidence`.
7. **Shadow run.** Run old and new side by side for one refresh cycle; diff
   outputs. No cutover if any unexplained diff exists.
8. **Rollback rehearsal.** Flip the flag off, confirm baseline output is
   restored, record in `rollback_evidence`.
9. **Post gate.**
   `py -3.11 -B scripts/check_migration_guardrails.py --engine <engine.py> --phase post --tests <targeted tests> --json`
   The ledger row must be `VERIFIED` and all evidence fields populated.
10. **Cutover and record.** Enable new path, keep fallback for one cycle, update
    registry/state/changelog, commit the single engine, and only then start the
    next engine.

## VERIFICATION MATRIX

| Check | Pass criterion | Evidence |
|---|---|---|
| Compile/import | `compile()` clean under `py -3.11`; import smoke clean | gate output |
| Unit/contract tests | All targeted tests pass; new regression tests included | pytest output |
| Key parity | Zero missing/extra keys for engine primary key | parity report |
| Row-count parity | Exact match for the window (or documented source change) | parity report |
| Numeric parity | Exact for OHLC/volume/turnover; <=1e-6 for derived values | parity diff |
| Date coverage | No missing trading dates vs holiday calendar; no stale/future `as_of_date` | coverage check |
| Schema contract | Columns/types identical or breaking change documented with consumer update | schema diff |
| Invariants | No negative price, high >= low, OHLC consistency, delivery bounds, no lookahead | invariant tests |
| Raw immutability | No mtime/content change under raw dirs | manifest check |
| DB boundary | DSN host is `veda-postgres` / port `5433`; no `5432` / redis references | gate output |
| Idempotency | Re-run gives identical output; no duplicate rows | re-run diff |
| Performance | Runtime <= 1.15x baseline or within stage timeout | timing log |
| API contract | OpenAPI/response baseline diff reviewed; no unintended change | API baseline diff |
| Secret scan | Zero findings | gate output |
| Rollback | Flag off restores baseline exactly | rollback log |
| Docs | Registry/state/changelog/ledger updated | review checklist |

## STOP CONDITIONS

Stop the migration and mark the ledger `BLOCKED` if any of these occurs:

- Any primary-key or row-count mismatch not explained by a documented source change.
- Any write/delete/rename inside a raw data directory.
- Any connection to PostgreSQL `5432` or `bitsonline-redis`, or any secret in
  source/logs/commits.
- Live order path reachable without explicit gate or risk check passing by default.
- Missing trading date or look-ahead/data-leak in a test.
- Any targeted test failure or compile error.
- Cannot prove rollback.
- Runtime regression beyond budget or stage timeout.
- Undocumented change to another engine, backend router, or frontend surface.

## TOOLING

### Gate script

```powershell
# Pre-commit style (staged files only; also run by .githooks/pre-commit)
py -3.11 -B scripts/check_migration_guardrails.py --staged

# Single-engine check against working tree changes
py -3.11 -B scripts/check_migration_guardrails.py --engine engines/analytics/price_adjustment_engine.py

# Pre gate (warns if ledger row missing)
py -3.11 -B scripts/check_migration_guardrails.py --engine engines/analytics/price_adjustment_engine.py --phase pre

# Post gate (requires VERIFIED ledger row + evidence fields + passing tests)
py -3.11 -B scripts/check_migration_guardrails.py --engine engines/analytics/price_adjustment_engine.py --phase post --tests tests/test_price_adjustment_engine.py --json

# Safety-critical engine change
py -3.11 -B scripts/check_migration_guardrails.py --engine engines/execution/order_manager.py --ack-safety
```

Exit codes: `0` pass (warnings allowed), `1` blocked, `2` usage error.

What the script blocks automatically:

- data files in Git (any `data/` path)
- files outside single-engine scope when `--engine` is set (except `tests/`, `docs/`, and explicit `--allow` files)
- secrets matching common key/token/assignment patterns (values are never printed)
- UTF-8 BOM in `.py`
- syntax errors under Python 3.11
- hardcoded drive-letter paths
- `eval()` / `exec()`
- references to PostgreSQL `5432` or `bitsonline-redis`
- lines that combine a raw-data path token with a write/delete operation
- execution/broker changes without `--ack-safety`
- `--phase post` without a `VERIFIED` ledger row, missing evidence fields, or missing/failing `--tests`

Warnings (non-blocking): `pickle.load`, non-ASCII `print()` on Windows path.

### Hard-to-automate rules

These remain manual review gates and are recorded in the migration card:

- true parity of outputs on the 3 baseline windows
- raw-data mtime/content manifest comparison for production data directories
- rollback rehearsal on real data
- proof that no downstream engine needs a companion update (or the companion is
  declared with `--allow` and migrated in the same commit)
- human sign-off on execution/broker safety changes

## LEDGER SCHEMA

`docs/governance/MIGRATION_LEDGER.csv` columns:

| Column | Meaning |
|---|---|
| `engine` | Repo-relative path to the migrated engine file |
| `phase` | Wave/phase number from the migration plan (e.g. `1`, `2`, `2B`) |
| `wave` | Optional wave label |
| `status` | `PLANNED`, `PRE_VERIFIED`, `IN_PROGRESS`, `SHADOW`, `VERIFIED`, `ROLLED_BACK`, `BLOCKED` |
| `flag` | Env flag controlling old/new path (e.g. `ENGINE_PRICE_ADJUSTMENT_V2`) |
| `baseline_evidence` | Path/hash of baseline snapshot (latest + 2022 window + 3 stress dates) |
| `verification_evidence` | Path/hash of parity report and test run |
| `rollback_evidence` | Path/hash of rollback rehearsal |
| `commit` | Commit SHA once accepted |
| `migrated_on` | Date `YYYY-MM-DD` |
| `notes` | Free text; blocking reason when `BLOCKED` |

## CHANGE CONTROL

Changes to this guardrail file, the gate script, the ledger schema, or the
pre-commit hook are themselves single-purpose changes: one commit, tests
updated, and documented in `CHANGELOG.md`. The guardrail may be tightened at
any time; loosening a rule requires explicit user approval and a recorded
reason in `MIGRATION_LEDGER.csv` notes for the affected engine.
