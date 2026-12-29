# Validation Record

## Commands

```text
py -3.11 -m pytest tests/test_quantitative_phase3_phase4.py -q
py -3.11 -m py_compile engines/analytics/enhanced_rrg_engine.py engines/analytics/max_pain_gex_engine.py engines/fundamentals/piotroski_fscore_engine.py engines/fundamentals/altman_zscore_em_engine.py tests/test_quantitative_phase3_phase4.py
```

## Results

- Focused pytest: **4 passed**.
- Python compilation: **passed**.
- Covered edge cases: missing/zero prices, duplicate strikes, missing OI,
  quality-of-earnings scoring, zero denominators, negative equity, and unknown
  status propagation.