# Phase 2 Multi-Factor Risk and Stress Engine

## Baseline

- Date: 2026-08-27
- Scope: stateless local-data calculation library
- Inputs: pandas DataFrames of daily returns or prices, NumPy weights/covariance arrays, and named factor shock mappings
- Existing risk batch engines remain separate; factor/stress row-processing paths were later refactored on 2026-09-03
- Out of scope: database/cloud infrastructure, ingestion, persistence, API, frontend, order execution, and portfolio state

The repository already contained file-backed R2/R3 risk runners. This increment adds a pure function seam for reusable factor-risk calculations without coupling the new mathematics to those runners.