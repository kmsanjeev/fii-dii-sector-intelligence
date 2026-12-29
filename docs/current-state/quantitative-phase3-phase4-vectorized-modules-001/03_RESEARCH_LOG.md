# Research and Decision Log

| Date | Decision | Rationale |
|------|----------|-----------|
| 2026-08-26 | Use namespace-package-compatible module paths | `engines/analytics` and `engines/fundamentals` contain no `__init__.py`; imports work with the existing repository layout. |
| 2026-08-26 | Use forward-fill only for RRG inputs | Backward fill could introduce future information and look-ahead bias. |
| 2026-08-26 | Aggregate duplicate option strikes | Broker chains may contain separate call/put or duplicate strike rows; aggregation preserves total OI before payout calculation. |
| 2026-08-26 | Mark invalid Piotroski/Altman records `Unknown` | Treating missing or zero-denominator data as healthy would create false investment evidence. |
| 2026-08-26 | Keep negative equity in Altman X4 | Negative book equity is meaningful distress information and must not be clipped or discarded. |
| 2026-08-26 | Do not add a market refresh log entry | This change computes no new market dataset and does not run ingestion. |