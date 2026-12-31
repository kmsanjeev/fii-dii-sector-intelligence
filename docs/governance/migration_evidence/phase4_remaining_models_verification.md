# Migration verification — Phase 4 remaining ML models

Date: 2026-12-31
Tests: `tests/test_phase4_models_insider.py` (5 passed)

| Engine | Baseline defect | Change | Verification |
|---|---|---|---|
| `engines/ml/accumulation_model.py` | Circular target / snapshot CV ordered by bull score / in-sample scoring | Added `validate_training_panel()` requiring date column + >=10 unique point-in-time dates; `run()` refuses snapshot training; valid panels sorted chronologically before TimeSeriesSplit | `validate_training_panel` cases + `run()` returns False on single snapshot |
| `engines/ml/bull_run_model.py` | No temporal CV; snapshot leakage; class-count/probability misalignment when classes missing; in-sample scoring | Added `validate_training_panel()` guard; chronological sorting; fixed 6-class probability alignment via `_align_multiclass_proba` using `classes_`; fixed label/weights indexing | Panel guard + alignment unit test (`classes_=[1,4]` maps to positions 1/4, weighted score 68/38); snapshot `run()` returns False |
| `engines/ml/forward_return_model.py` | `TimeSeriesSplit` applied to symbol-major/shuffled row order | `_prepare_training()` sorts by `ref_date` before dropna/features/target | Shuffled labels test yields chronological X/y order |

Rollback: revert the three model files + test. Note: existing saved model artifacts were trained before these guards; retrain only with a multi-date point-in-time panel. Scores remain research/probabilistic, not validated trading signals.
