# Quantitative Phase 3/4 Vectorized Modules

## Baseline

- Date: 2026-08-26
- Repository: `fii-dii-sector-intelligence`
- Scope: local-data quantitative calculation library only
- Input model: pandas Series/DataFrames and broker API mappings
- Explicitly out of scope: cloud databases, data acquisition, API routes,
  frontend, order execution, portfolio state, ML, prediction, and runtime
  provider contracts

Before this increment, the repository had no canonical implementation for the
requested Enhanced EMA RRG, Max Pain, Piotroski F-Score, or Altman Emerging
Market calculations at the requested module paths.