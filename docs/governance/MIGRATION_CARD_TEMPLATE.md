# MIGRATION CARD — <engine path>

Copy this file per engine (for example `docs/governance/migration_cards/<engine>.md`) before starting.
Do not edit the engine until sections 1-4 are complete.

## 1. Identity

| Field | Value |
|---|---|
| Engine | `engines/...` |
| Migration phase / wave | |
| Risk level | LOW / MEDIUM / HIGH / SAFETY-CRITICAL |
| Feature flag | `ENGINE_<NAME>_V2=1` |
| Owner / reviewer | |
| Ledger status | `PLANNED` |

## 2. Contract

| Field | Value |
|---|---|
| Inputs (files/tables/API) | |
| Outputs (files/tables/API) | |
| Primary key | |
| Schedule stage (if any) | |
| Downstream consumers | |
| Invariants (counts, dates, units, null rules) | |
| Known audit defects being fixed | |

## 3. Pre-migration baseline (M-08)

| Window | Path / hash | Row count | Key count | Captured on |
|---|---|---|---|---|
| Latest session | | | | |
| 2022-01-01 window | | | | |
| Stress: corporate action date | | | | |
| Stress: symbol-change date | | | | |
| Stress: expiry / no-trade day | | | | |

Raw-data manifest hash (if applicable): ____________________

## 4. Characterisation tests

| Test | Purpose | Initial status |
|---|---|---|
| | | |
| | | |

## 5. Verification matrix (M-09)

| Check | Result | Evidence path |
|---|---|---|
| Compile / import | | |
| Unit / contract tests | | |
| Key parity | | |
| Row-count parity | | |
| Numeric parity | | |
| Date coverage | | |
| Schema contract | | |
| Invariants | | |
| Raw immutability | | |
| DB boundary | | |
| Idempotency | | |
| Performance | | |
| API contract | | |
| Secret scan | | |

## 6. Shadow run

- Old vs new diff summary:
- Unexplained differences:
- Cutover decision: GO / NO-GO

## 7. Rollback rehearsal (M-10)

- Flag-off command:
- Baseline restored: YES / NO
- Evidence path:

## 8. Review checklist

- [ ] One engine per commit; companions declared with `--allow`
- [ ] Raw data untouched
- [ ] No secrets, no port 5432 / `bitsonline-redis`
- [ ] No live/paper trading wiring (`--ack-safety` if safety-critical)
- [ ] Tests pass; compile clean; no BOM; no hardcoded drive paths
- [ ] `MODULE_REGISTRY.md`, `PROJECT_MASTER_STATE.md`, `CHANGELOG.md` updated
- [ ] Ledger row set to `VERIFIED`
- [ ] User reviewed commit; no `git add -A`

## 9. Post gate command

```powershell
py -3.11 -B scripts/check_migration_guardrails.py --engine <engine path> --phase post --tests <targeted tests> --json
```
