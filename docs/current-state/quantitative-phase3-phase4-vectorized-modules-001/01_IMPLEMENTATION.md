# Implementation Record

## Modules

1. `engines/analytics/enhanced_rrg_engine.py`
   - Aligns and sorts price series.
   - Uses forward-fill only; zero/non-finite prices become unavailable.
   - Calculates EMA relative strength, rolling SMA normalization, ROC, EMA
     momentum, and vectorized quadrant labels.
2. `engines/analytics/max_pain_gex_engine.py`
   - Accepts DataFrames or broker mappings.
   - Coerces numeric fields, removes invalid strikes, aggregates duplicate
     strikes, and treats missing/negative OI conservatively.
   - Uses NumPy broadcasting and matrix multiplication for the payout surface.
3. `engines/fundamentals/piotroski_fscore_engine.py`
   - Calculates all nine binary signals, total score, and quality status.
   - Invalid or zero ratio denominators produce conservative `Unknown` status.
4. `engines/fundamentals/altman_zscore_em_engine.py`
   - Implements `Z = 3.25 + 6.56X1 + 3.26X2 + 6.72X3 + 1.05X4`.
   - Uses ROA for X2, handles zero denominators, and preserves negative equity.

## Complexity

- RRG and fundamental overlays: O(N) over observations/rows.
- Max Pain: O(S^2) for S unique strikes because every candidate settlement
  price is evaluated against every option strike; the work is vectorized in
  NumPy and avoids Python iteration over chain rows.