# Migration baseline/verification — Phase 6 Engine 1: education inventory root

Date: 2026-12-31
Engine: `engines/education/m001_existing_education_logic_inventory.py`
Tests: `tests/test_inventory_root_fix.py`

## Baseline defect

`ROOT = Path(__file__).resolve().parents[3]` resolved one level above the repo
(`D:\Projects`), so standalone runs scanned the wrong tree and wrote the inventory under
`D:\Projects\docs\current-state\...` outside the repository.

## Change

`ROOT = Path(__file__).resolve().parents[2]` (repository root). Output path now inside
repo docs/current-state/p023.

## Verification

- `pytest tests/test_inventory_root_fix.py tests/test_veda_p024_marriage.py -q`: 8 passed.
- Guardrail post gate PASS; revert one-line change to roll back.
