# Research and Decision Log

| Date | Decision | Rationale |
|------|----------|-----------|
| 2026-08-27 | Add a separate stateless module | Existing risk engines own file I/O and batch orchestration; pure calculations need independent testing and reuse. |
| 2026-08-27 | Estimate B with multivariate least squares | Pairwise covariance ratios do not control for correlated factors; OLS matches `R = F @ B.T + E`. |
| 2026-08-27 | Use `ddof=1` for factor and residual variance | Sample covariance is appropriate for historical estimation and is explicit in the contract. |
| 2026-08-27 | Drop incomplete aligned return rows | Forward-filling prices can manufacture returns; no future information is introduced. |
| 2026-08-27 | Reject missing/extra shock names | Silent factor misalignment can produce materially wrong stress results. |
| 2026-08-27 | Keep covariance jitter only for Cholesky fallback | Numerical stabilization is bounded and only applied when decomposition fails. |
| 2026-09-03 | Add covariance and variance hardening | Materially invalid covariance matrices and negative variance must fail explicitly rather than produce unsafe risk values. |
| 2026-09-03 | Remove legacy risk-engine row iteration | Active factor/stress paths must avoid `iterrows()` while preserving output schemas and missing-history behavior. |
| 2026-09-09 | Add compatibility adapter | The stateless calculations need a stable snapshot seam before API and scheduler migration. |
| 2026-09-09 | Add `legacy`/`shadow`/`stateless` mode resolution | Rollout must be reversible; invalid or unset configuration safely remains on `legacy`. |
| 2026-09-09 | Add deterministic reconciliation helpers | Old/new metrics require explicit absolute/relative tolerance classification before production activation. |
| 2026-09-09 | Fail closed for non-legacy API modes | Shadow/stateless execution is not production-ready until real-data reconciliation and scheduler wiring pass. |