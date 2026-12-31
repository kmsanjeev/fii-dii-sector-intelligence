# Migration baseline/verification — Phase 6 Engine 2: marriage inventory root

Date: 2026-12-31
Engine: `engines/marriage/m001_existing_marriage_logic_inventory.py`
Tests: `tests/test_inventory_root_fix.py`, `tests/test_veda_p024_marriage.py`

## Baseline defect

`ROOT = Path(__file__).resolve().parents[3]` resolved one level above the repo; default
`inventory_repository()` scanned `D:\Projects` and wrote output outside the repository.

## Change

`ROOT = Path(__file__).resolve().parents[2]` (repository root); `OUTPUT_PATH` now under
repo `docs/current-state/p024/m001_inventory.json`.

## Verification

- `pytest tests/test_inventory_root_fix.py tests/test_veda_p024_marriage.py -q`: 8 passed.
- Guardrail post gate PASS; revert one-line change to roll back.
