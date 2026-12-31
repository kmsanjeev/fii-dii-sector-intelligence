# ₹10 Lakh Seed Capital Rules + RSI Cross Multi-Timeframe Dry Run

**Date:** 2026-12-30  
**Status:** RESEARCH / DRY RUN ONLY — not wired to orders, Paper Book, or live trading  
**Data:** RSI Cross DuckDB `futures_bars` — 307 symbols, 249,615 daily bars, 2021-11-24 → 2026-12-24

---

## 1. ₹10 Lakh Seed Capital Rules (provisional)

These rules are deliberately conservative and instrument-agnostic; a cash-equity
delivery implementation is the cleanest fit for a ₹10L account because stock
futures have lot minimums (1 lot often ₹2L–₹15L notional) that can violate the
risk/notional caps below. Futures are allowed only when 1 lot fits all caps.

| Rule | Value | Rationale |
|---|---:|---|
| Seed capital | ₹10,00,000 | Fixed research account |
| Risk per trade | 0.50% = **₹5,000** | Survive normal losing streaks |
| Max open positions | **3** | Concentration cap for a small book |
| Max total open risk | 1.50% = **₹15,000** | Caps correlated simultaneous exposure |
| Max position notional | 20% of equity = **₹2,00,000** initial | No leverage; cash-equity mode |
| Leverage | **None** (1x) | Seed-capital preservation |
| Averaging / pyramiding | **Forbidden** | No martingale or size-up on losers |
| New entries | Next bar open after closed-bar signal | No same-bar look-ahead |
| Stops | Mandatory `entry − 2×ATR(14)` for RSI Cross plans | Risk is defined before entry |
| Daily loss halt | −1.0% (₹10,000) | Stop trading for the day |
| Weekly loss halt | −2.0% (₹20,000) | Stop for the week |
| Max drawdown pause | 12% from peak (₹1,20,000) | Paper-only review; no new positions |
| Costs | 3 bps slippage/side + 5 bps round-trip fee base; sensitivity checked at 20/30 bps | Futures-like estimate; cash delivery actuals must be broker-verified |
| Entry priority when signals exceed slots | Highest `RSI − RSI-MA` cross strength first (provisional) | Deterministic, known at signal bar; not yet forward-validated |

**Position sizing formula (long-only dry run):**

```text
risk_budget   = min(0.5% × equity, max_open_risk − current_open_risk)
notional_cap  = 20% × equity
qty           = floor(min(risk_budget / (entry − stop),
                          notional_cap / entry,
                          available_cash / entry))
if qty < 1 or planned_risk > risk_budget: skip the trade
```

**Promotion gates before implementation / live or paper wiring:**

- ≥100 out-of-sample/capital-constrained trades
- positive net return after costs, PF ≥ 1.20, expectancy > 0
- max drawdown ≤ 12%, positive across at least two independent sub-periods/regimes
- economic hurdle: annualised return materially above cash/Nifty alternative
  (current target: ≥ 12% p.a. on the research book)
- 4–8 weeks forward paper only after all backend gates pass
- no strategy reaches orders without separate governance approval

---

## 2. Strategy plans researched (dry run)

All plans use RSI(14) vs SMA(14 of RSI) cross-up entries, next-bar open fill,
long-only, 2×ATR(14) initial stop, cross-down exit at next open, and max-hold
exit. Capital simulation follows the ₹10L rules above with
`entry_ranking = rsi_gap_desc`.

| Plan | TF | Signals (trades) | Net win % | Avg net % | Total R | PF | DD R | Fits ₹10L | ₹10L net P&L | Return % | Cap DD % | Verdict |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---|
| RSI Weekly Cross | 1W | 3,010 | 34.72 | +1.394 | +334.355 | 1.44 | 125.27 | 132 taken / 2,878 skipped | **+₹67,485** | **+6.75%** | 9.26% | Only positive; return too low |
| RSI Weekly + Nifty > SMA200 | 1W | 2,139 | 31.09 | +0.738 | +167.805 | 1.30 | 158.16 | 97 taken / 2,042 skipped | +₹63,463 | +6.35% | 6.55% | Lower DD, lower return |
| RSI Daily Cross | 1D | 15,987 | 31.81 | +0.012 | −124.99 | 0.97 | 572.71 | 569 taken / 15,418 skipped | −₹1,90,357 | −19.04% | 21.26% | Reject |
| RSI Daily + Nifty > SMA200 | 1D | 10,182 | 31.28 | −0.091 | −199.10 | 0.93 | 436.78 | 382 taken / 9,800 skipped | −₹91,627 | −9.16% | 12.83% | Reject |
| Weekly trend + Daily entry (MTF) | 1W+1D | 6,269 | 31.25 | −0.164 | −212.07 | 0.87 | 299.07 | 657 taken / 5,612 skipped | −₹1,99,305 | −19.93% | 22.16% | Reject |
| MTF + Nifty regime | 1W+1D | 4,610 | 30.37 | −0.272 | −240.23 | 0.80 | 241.67 | 468 taken / 4,142 skipped | −₹1,31,313 | −13.13% | 16.62% | Reject |
| RSI Monthly Cross | 1M | 367 | 43.32 | +0.889 | +10.48 | 1.14 | 16.60 | 49 taken / 318 skipped | −₹2,561 | −0.26% | 1.74% | Small sample; reject |

Notes:
- “Signals (trades)” are independent signal outcomes; “Fits ₹10L” is the
  chronological capital-constrained portfolio (slots, risk, notional, cash caps).
- 2,878 of 3,010 weekly signals are skipped mainly because only 3 concurrent
  positions and 20% notional caps fit at once; the return is therefore heavily
  selection-dependent.
- With alphabetical (`symbol`) ordering instead of cross-strength ranking, the
  weekly plan returned only **+₹3,411 (+0.34%)**; with `rsi_gap_desc` it was
  **+₹67,485 (+6.75%)**. Ranking is a real research variable, not a free edge.
- Cost sensitivity (weekly, `rsi_gap_desc`): at 20 bps fee + 3 bps/side
  slippage → +5.85% / DD 9.73%; at 30 bps → +5.29% / DD 10.01%. Still weak.
- A 5-position variant was tested and was **negative** (−2.01%) under the same
  risk rules; the 3-position rule is retained.

---

## 3. Timeframe / "weekly success rate" finding

Earlier success-rate impressions came from **the weekly chart**. Our raw forward
evidence is consistent with that:

- Weekly cross-up forward positive-return rate: **51.2% (1W)**, **53.1% (4W)**,
  **51.4% (8W)**, **52.5% (12W)**.
- Daily cross-up forward positive rate: ~49–52%.
- Monthly cross-up forward positive rate: ~43–51% (small sample).

But that is only a raw forward-return hit rate. Once mandatory ATR stops,
cross-down exits, max-hold and costs are applied, the weekly strategy’s **net
win rate is 34.72%** — still positive expectancy because winners are larger
(avg win +12.67% vs avg loss −4.61%, PF 1.44). Daily and multi-timeframe
variants are outright negative. So: **weekly is the only RSI Cross timeframe
that survives first-pass dry-run research, but it does not yet clear the ₹10L
economic hurdle.**

---

## 4. Decision

- **Do not implement live/paper trading yet** for any strategy.
- Keep **RSI Cross Weekly** as the only candidate for further research.
- Reject for now: RSI Cross 1D, 1W+1D MTF, 1M (insufficient sample), and the
  legacy ORB+VWAP / selection-ORB strategies.
- Collect forward real-futures sessions (January/February contracts), test
  regime/ranking robustness out-of-sample, and improve the weekly capital
  utilisation/risk-reward before any implementation.
- ₹10L dry run is capital-constrained and does **not** repeat the previous
  “−₹14 lakh on ₹10 lakh” problem: no 1-lot aggregate notional; max position
  notional is 20% of equity and cash is tracked.

---

## 5. Implementation artifacts

| File | Purpose |
|---|---|
| `engines/backtest/rsi_cross_strategy.py` | RSI Cross multi-timeframe dry-run engine + ₹10L capital simulator |
| `scripts/rsi_cross_dry_run.py` | CLI runner; output `data/execution/rsi_cross_dry_run_last.json` (gitignored) |
| `tests/test_rsi_cross_strategy.py` | 4 tests (indicators/ATR, metrics, capital caps/ranking, next-bar entry) |
| `docs/research/SEED_CAPITAL_10L_AND_RSI_CROSS_DRY_RUN.md` | This document |

**Not changed:** no Trade Desk live/paper execution wiring, no orders, no
strategy promotion. Existing ORB replay UI remains `REPLAY ONLY · UNCALIBRATED`.

---

## 6. 10-Year Rebuild Validation (2026-12-30 follow-up)

To remove the 5-year / monthly sample limitation, RSI Cross was rebuilt into a
separate DB: `data/rsi_cross/rsi_cross_10y.duckdb` (existing 5-year DB intact).

- 2,494 F&O bhavcopy files (2016-2026), **371 symbols**, **468,573 continuous bars**
- Date range: **2016-11-28 -> 2026-12-28**
- 59 builder-flagged suspect-drop events; dry run excludes trade windows within
  -120 days .. +15 days of each event (`--include-suspect` disables this).
- Nifty regime history is available from 2021-11 onward only in the rebuilt DB;
  2017-2021 regime-filtered rows have no trades (caveat for regime rows).

### 10-year results (10L rules, cross-strength entry ranking)

| Plan | TF | Trades | Net win % | Avg net % | Total R | PF | Exp R | Cap taken | Cap net P&L | Cap return % | Cap DD % |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Weekly cross | 1W | 5,955 | 32.46 | +1.036 | +372.59 | 1.24 | +0.063 | 259 | +Rs 26,894 | +2.69 | 11.00 |
| Daily + Nifty regime | 1D | 10,194 | 31.16 | -0.088 | -209.20 | 0.93 | -0.021 | 381 | -Rs 64,194 | -6.42 | 13.10 |
| MTF weekly trend + daily entry | 1W+1D | 11,774 | 31.44 | +0.027 | -137.09 | 0.95 | -0.012 | 1,135 | -Rs 41,962 | -4.20 | 18.59 |
| MTF + Nifty regime | 1W+1D | 4,613 | 30.78 | -0.232 | -212.20 | 0.82 | -0.046 | 470 | -Rs 1,17,101 | -11.71 | 14.95 |
| Monthly cross | 1M | 1,040 | 44.71 | +3.417 | +104.95 | 1.56 | +0.101 | 114 | +Rs 21,965 | +2.20 | 2.90 |


### 10-year sub-period findings (the key result)

The extra history changed the conclusion materially (the 5-year window was benign):

- Weekly: 2017-2021 PF 1.21, but the 10L capital book was -1.53%; 2022-2024 PF 1.53, +7.78%; 2025-2026 PF 0.92 (negative expectancy).
- Weekly + Nifty regime: 2017-2021 has no trades (Nifty history cached only from 2021-11); 2022-2024 PF 1.80, +6.10%; 2025-2026 PF 0.56, -2.09%.
- Monthly: 2017-2021 PF 2.06, +3.46%; 2022-2024 PF 1.67, -0.75%; 2025-2026 PF 0.94, -1.76%.
- Daily and MTF variants remain negative/weak.

### Revised decision after 10-year validation

- The 5-year weekly +6.75% capital return was period-dependent; over 10 years the
  weekly 10L capital book returns only +2.69% total (DD 11.0%), and monthly only
  +2.20% total (DD 2.9%). Neither clears the economic hurdle or recent-period
  robustness gate.
- No RSI Cross timeframe is approved for implementation, paper trading, or UI
  strategy promotion.
- RSI Cross remains research-only. Next research should target why 2025-2026
  decayed (regime, exits, signal filter, universe/liquidity) or investigate a
  different strategy family; do not tune on the holdout.


---

## 7. Weekly Checkpoint Study (2026-12-30 follow-up)

Pre-declared 19 checkpoint variants + 6 combinations were tested on the 10-year
weekly DB (same 10L rules, stop 2xATR, max hold 12 weeks, entry ranking
rsi_gap_desc). Key results:

| Variant | Trades | Win % | PF | Exp R | Total R | Cap taken | Cap return (10y) | Cap DD % | 2017-21 / 22-24 / 25-26 Exp R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Baseline | 5,955 | 32.46 | 1.24 | +0.063 | +372.59 | 259 | +2.69% | 11.00 | 0.054 / 0.136 / -0.021 |
| Above 50-week SMA | 3,007 | 32.76 | 1.38 | +0.095 | +285.36 | 244 | +15.82% | 3.97 | 0.093 / 0.140 / +0.011 |
| **Above 50W SMA + RSI<65** | **2,310** | **32.68** | **1.45** | **+0.112** | **+259.09** | **184** | **+22.03%** | **7.15** | **0.103 / 0.168 / +0.034** |
| 50W SMA + RSI<65 + hold 16w | 2,301 | 32.72 | 1.49 | +0.122 | +281.12 | 240 | +8.86% | 5.85 | 0.105 / 0.196 / +0.028 |
| RSI 40-65 only | 4,524 | 31.90 | 1.27 | +0.070 | +315.55 | 195 | +10.61% | 4.14 | 0.047 / 0.163 / -0.013 |
| Breakeven after +1R | 5,992 | 30.81 | 1.25 | +0.063 | +376.46 | 193 | +12.66% | 5.65 | 0.057 / 0.134 / -0.023 |
| Max hold 24 weeks | 5,818 | 32.21 | 1.34 | +0.090 | +520.80 | 214 | +8.83% | 7.96 | 0.092 / 0.173 / -0.029 |

Findings:
- The **50-week SMA trend checkpoint** is the meaningful improvement: fewer,
  higher-quality signals, PF 1.24 -> 1.38, expectancy +0.063R -> +0.095R,
  capital return +2.69% -> +15.82%, max DD 11.0% -> 3.97%, and all three
  sub-periods have positive expectancy.
- Adding **RSI < 65** improves further to PF 1.45, expectancy +0.112R,
  capital return +22.03%, DD 7.15%, with all sub-periods positive. It is the
  best candidate from this study.
- Breadth, volume, Nifty-regime and standalone exit checkpoints did not improve
  robustness consistently (Nifty regime has no 2017-2021 history; 2025-2026 was
  negative in most variants).

**Still not implementation-ready:** +22% over ~10 years is ~2% p.a., below the
12% p.a. economic hurdle, and 184 capital-constrained trades is a small sample
from an in-sample checkpoint search. Next step is forward paper logging of the
weekly **Above 50W SMA + RSI<65** candidate under 10L rules (no orders) for
8-12 weeks; do not add more tuning or wire to live/paper book yet.


---

## 8. ADX > 20 Checkpoint Study (2026-12-30 follow-up)

ADX(14) checkpoint tested with weekly RSI(14) crossover SMA(14); results logged
in data/execution/rsi_weekly_adx_10y.json.

| Variant | Trades | Win % | PF | Exp R | Total R | Cap taken | Cap return 10y | Cap DD % | 2017-21 / 22-24 / 25-26 Exp R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Baseline RSI cross | 5,955 | 32.46 | 1.24 | +0.063 | +372.59 | 259 | +2.69% | 11.00 | 0.054 / 0.136 / -0.021 |
| ADX > 20 | 3,564 | 33.45 | 1.22 | +0.058 | +205.84 | 261 | +2.48% | 6.81 | 0.050 / 0.130 / -0.029 |
| ADX > 20 + RSI < 65 | 2,810 | 33.45 | 1.25 | +0.066 | +185.51 | 252 | -1.77% | 8.62 | 0.054 / 0.160 / -0.022 |
| ADX > 20 + SMA50 | 1,586 | 32.03 | 1.23 | +0.059 | +94.23 | 270 | +12.38% | 6.84 | 0.064 / 0.113 / -0.071 |
| ADX > 20 + SMA50 + RSI < 65 | 936 | 31.62 | 1.31 | +0.080 | +75.22 | 268 | -1.00% | 7.10 | 0.074 / 0.171 / -0.070 |
| ADX > 25 + SMA50 + RSI < 65 | 421 | 33.97 | 1.58 | +0.135 | +56.65 | 208 | +9.37% | 4.82 | 0.078 / 0.287 / -0.044 |
| ADX > 20 + SMA50 + hold 16w | 1,575 | 32.00 | 1.29 | +0.073 | +115.52 | 261 | +10.92% | 6.91 | 0.072 / 0.141 / -0.076 |

Conclusion: ADX > 20 does **not** improve the weekly RSI Cross edge. It raises
the win rate slightly but lowers expectancy/PF on the full sample and makes the
2025-2026 period worse in every ADX variant (all negative expectancy). ADX > 25
with SMA50 + RSI<65 has a high full-period PF (1.58) but only 421 trades and
2025-2026 expectancy -0.044R. Keep ADX out of the weekly candidate; the best
robust checkpoint remains **Weekly close above 50-week SMA + RSI < 65**.


---

## 9. Short-Side Check (2026-12-30 follow-up)

Pure weekly RSI Cross short test (cross-down entry, next weekly open; stop
entry + 2*ATR; exit on cross-up / max hold 12 weeks; 20% futures-style margin
reserved for shorts). Results logged in
data/execution/rsi_weekly_pure_cross_long_short_dry_run.json.

| Variant | Trades | Win % | PF | Exp R | Total R | Cap taken | Cap return 10y | Cap DD % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Long only | 5,955 | 32.46 | 1.24 | +0.063 | +372.59 | 259 | +2.69% | 11.00 |
| **Short only** | **5,964** | **31.41** | **0.77** | **-0.072** | **-432.24** | **247** | **-9.14%** | **14.64** |
| Long + short both | 7,176 | 32.00 | 0.95 | -0.014 | -99.73 | 211 | +0.60% | 7.20 |

Short-only is negative in every sub-period (2017-2021 -0.061R, 2022-2024
-0.105R, 2025-2026 -0.047R). Short side is rejected; keep long-only research.


---

## 10. Long + Short Checkpoint Dry Run (2026-12-30 follow-up)

Both-direction support was added to the research engine (LONG / SHORT / BOTH,
with symmetric trend filter for shorts: close below 50-week SMA; short stop
entry + 2*ATR; exit on cross-up / max hold 12 weeks; 20% futures margin
reserved). Results logged in data/execution/rsi_weekly_long_short_checkpoints_10y.json.

| Variant | Trades | Win % | PF | Exp R | Total R | Cap taken | Cap return 10y | Cap DD % | 17-21 / 22-24 / 25-26 Exp R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Long only (SMA50 + RSI<65) | 2,310 | 32.68 | 1.45 | +0.112 | +259.09 | 184 | +22.03% | 7.15 | 0.103 / 0.168 / +0.034 |
| Short only (below SMA50) | 2,527 | 32.45 | 0.89 | -0.027 | -67.02 | 240 | +2.74% | 4.88 | 0.050 / -0.092 / -0.078 |
| Short only (below SMA50 + RSI>35) | 2,229 | 32.35 | 0.91 | -0.022 | -48.43 | 233 | +5.17% | 3.78 | 0.063 / -0.093 / -0.073 |
| Both (SMA50) | 4,998 | 32.59 | 1.18 | +0.043 | +213.45 | 225 | +7.40% | 4.53 | 0.077 / 0.057 / -0.036 |
| Both (SMA50 + RSI 35-65) | 4,003 | 32.45 | 1.21 | +0.051 | +203.36 | 254 | -3.44% | 5.90 | 0.089 / 0.061 / -0.022 |
| Both (SMA50 + RSI<65) | 4,303 | 32.51 | 1.18 | +0.043 | +184.76 | 186 | +9.73% | 7.12 | 0.079 / 0.055 / -0.029 |

Finding: both-direction support is implemented, but the short book is a
consistent drag (PF < 1, negative expectancy in 2022-2024 and 2025-2026). The
combined long+short book underperforms long-only on PF, capital return and
drawdown. Recommendation: keep the strategy long-only for now; if both sides
are required, split into separate long and short sleeves and require the short
sleeve to prove positive expectancy in forward paper before enabling it.


---

## 11. Weekly 52-Week Low / High Dry Run (2026-12-30 follow-up)

New strategy module: engines/backtest/weekly_extremes_strategy.py; runner:
scripts/research_weekly_52w_extremes.py; returns logged in
data/execution/weekly_52w_extremes_10y.json.

Rules: weekly continuous-futures bars; 52-week lookback; 52W LOW -> LONG,
52W HIGH -> SHORT; proximity mode = weekly close within 3% of trailing 52W
low/high; new-extreme mode = weekly low/high breaches prior 52-week extreme.
Next weekly open entry; stop 2*ATR(14); exit stop or max hold 12 weeks; 3 bps
slippage/side + 5 bps round-trip fee; 10L rules; short reserved margin 20%.

| Variant | Trades | Win % | PF | Exp R | Total R | Cap taken | Cap return 10y | Cap DD % | 2017-21 / 2022-24 / 2025-26 Exp R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Long 52W low proximity 3% | 1,186 | 50.08 | 1.26 | +0.093 | +109.95 | 137 | -2.53% | 6.50 | -0.041 / +0.284 / +0.131 |
| Short 52W high proximity 3% | 2,216 | 40.70 | 0.78 | -0.119 | -264.38 | 177 | -8.45% | 13.67 | -0.083 / -0.187 / -0.024 |
| Both proximity 3% | 3,371 | 43.79 | 0.90 | -0.047 | -158.74 | 178 | -5.14% | 10.67 | -0.075 / -0.082 / +0.061 |
| Long new 52W low | 1,477 | 52.67 | 1.34 | +0.120 | +176.65 | 140 | -11.18% | 12.38 | -0.014 / +0.368 / +0.177 |
| Short new 52W high | 2,341 | 39.38 | 0.71 | -0.163 | -380.63 | 165 | -3.42% | 10.99 | -0.115 / -0.242 / -0.070 |
| Both new 52W extreme | 3,751 | 44.39 | 0.88 | -0.058 | -215.80 | 187 | -6.34% | 16.07 | -0.078 / -0.094 / +0.051 |

Findings: 52W-low LONG has a positive independent signal in 2022-2024 and
2025-2026 (PF 1.26-1.34, win ~50-53%) but was negative in 2017-2021 and the
capital-constrained 10L book is negative because 3 slots cannot take the many
low signals and the book is dominated by earlier-period trades. 52W-high SHORT
is decisively negative in every period (PF 0.71-0.78) - shorting 52W highs in a
rising market is a losing proposition. Both-direction 52W extremes are
negative. Neither side is implementation-ready.


---

## 12. Weekly 52W/ATH Extreme + Weekly RSI Crossover Reversal (2026-12-30 follow-up)

Clarified idea: 52-week LOW (ATL included) + weekly RSI(14) crossing above
SMA(14 of RSI) = LONG reversal; 52-week HIGH (ATH included) + weekly RSI(14)
crossing below SMA(14 of RSI) = SHORT reversal. Returns logged in
data/execution/weekly_52w_extremes_rsi_10y.json.

Definitions: weekly continuous-futures bars; 52-week lookback; proximity mode
weekly close within 3% of trailing 52W low/high; new-extreme mode weekly
low/high breaches prior 52-week low/high; same-week = extreme and RSI cross on
the same weekly bar; within_4w/8w = extreme occurred in the prior 4/8 weeks and
RSI crosses now. Next weekly open entry; stop 2*ATR(14); exit stop or max hold
12 weeks; 3 bps slippage/side + 5 bps round-trip fee; 10L rules; short margin
20%; 59 suspect corporate-action events excluded.

| Variant | Trades | Win % | PF | Exp R | Total R | Cap taken | Cap return 10y | Cap DD % | 2017-21 / 22-24 / 25-26 Exp R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Long 52W low + RSI cross same week | 13 | 30.77 | 0.93 | -0.039 | -0.51 | 13 | -0.21% | 1.81 | -0.262 / +0.512 / -0.294 |
| Short 52W high + RSI cross same week | 65 | 47.69 | 1.21 | +0.097 | +6.30 | 53 | +4.96% | 1.86 | +0.178 / +0.059 / +0.019 |
| Both extremes + RSI cross same week | 78 | 44.87 | 1.15 | +0.074 | +5.80 | 59 | +4.16% | 1.83 | +0.131 / +0.118 / -0.080 |
| Long 52W low + RSI cross within 4w | 882 | 47.28 | 1.10 | +0.039 | +34.49 | 121 | -2.98% | 5.55 | -0.087 / +0.274 / +0.019 |
| Short 52W high + RSI cross within 4w | 1,602 | 40.51 | 0.70 | -0.164 | -263.53 | 168 | -4.85% | 11.65 | -0.187 / -0.205 / -0.022 |
| Both + RSI cross within 4w | 2,475 | 42.91 | 0.81 | -0.093 | -230.33 | 172 | -11.08% | 13.43 | -0.152 / -0.093 / +0.002 |
| Both + RSI cross within 8w | 2,786 | 43.04 | 0.84 | -0.078 | -216.53 | 172 | -6.83% | 12.60 | -0.110 / -0.090 / -0.004 |
| Long new 52W low + RSI cross | 156 | 51.92 | 1.33 | +0.113 | +17.62 | 72 | -0.95% | 6.13 | -0.178 / +0.338 / +0.390 |
| Short new 52W high + RSI cross | 359 | 41.78 | 0.71 | -0.176 | -63.18 | 98 | -25.60% | 30.06 | -0.426 / -0.098 / +0.216 |
| Both new extreme + RSI cross | 515 | 44.85 | 0.83 | -0.088 | -45.56 | 140 | -4.00% | 12.26 | -0.341 / -0.024 / +0.297 |

Findings:
- Short 52W-high + RSI cross-down on the SAME weekly bar is the only variant
  positive in all three sub-periods (65 trades, PF 1.21, +4.96% over 10y,
  DD 1.86%), but the sample is too small to validate.
- Long 52W-low + RSI cross-up same week has only 13 trades over 10 years - too
  rare to be a strategy.
- Widening the extreme window to 4/8 weeks turns the short edge decisively
  negative; new-extreme long shows strong 2022-2026 expectancy (PF 1.33) but
  is negative in 2017-2021 and the 10L capital book is slightly negative.
- Overall neither the exact same-week reversal nor the window variants pass the
  validation gates; continue research/paper-only, no live wiring.


---

## 13. Exhaustive Lag Sweep: 52W Extreme -> Later Weekly RSI Crossover

The extreme and RSI cross need not be the same week. Exact lag sweep (extreme
exactly N weeks before RSI cross), proximity 3% and new-extreme modes,
directions LONG/SHORT/BOTH. Logged in
data/execution/weekly_52w_extremes_lag_sweep_10y.json.

Proximity 3% LONG (52W low -> RSI cross-up after N weeks):

| Lag (weeks) | Trades | Win % | PF | Exp R | Cap return 10y | Cap DD % | 17-21 / 22-24 / 25-26 Exp R |
|---:|---:|---:|---:|---:|---:|---:|---|
| 0 | 13 | 30.77 | 0.93 | -0.039 | -0.21% | 1.81 | -0.262 / +0.512 / -0.294 |
| 1 | 382 | 44.76 | 0.90 | -0.042 | -8.83% | 9.91 | -0.264 / +0.267 / -0.002 |
| 2 | 437 | 43.25 | 1.00 | -0.001 | +6.36% | 2.73 | -0.182 / +0.288 / +0.001 |
| 4 | 449 | 44.54 | 0.98 | -0.008 | +2.01% | 4.19 | -0.247 / +0.420 / -0.015 |
| 8 | 308 | 54.22 | 1.52 | +0.177 | -1.79% | 3.81 | +0.044 / +0.522 / +0.086 |
| **12** | **203** | **58.62** | **2.10** | **+0.317** | **+10.50%** | **2.03** | **+0.177 / +0.631 / +0.284** |
| 26 | 193 | 37.82 | 0.76 | -0.112 | -1.91% | 4.61 | -0.121 / -0.125 / -0.090 |
| 52 | 162 | 49.38 | 1.28 | +0.117 | +0.61% | 3.24 | +0.272 / +0.068 / -0.023 |

Short (52W high -> RSI cross-down): only lag 0 was positive (65 trades, PF
1.21, exp +0.097R, cap +4.96%, DD 1.86%, all periods positive). Every later
short lag was negative (PF 0.70-0.82, expectancy negative). Short remains
unvalidated at best.

Both directions: every proximity lag was negative (PF 0.76-0.97). New-extreme
mode: long lag 12 was the best (254 trades, PF 1.57, exp +0.187R, cap +3.94%,
DD 2.98%, 17-21 / 22-24 / 25-26 exp 0.149 / 0.555 / -0.006); new-extreme short
and both were negative across all lags.

Lead: LONG 52W low proximity + ~12-week wait + weekly RSI cross-up shows the
best full-period and capital results (PF 2.10, +10.5% over 10y, DD 2.03%, 79
capital-constrained trades). Caveat: this is the best cell of a 36-variant
lag sweep (multiple-testing/data-mining risk), 79 capital trades is small, and
it needs independent forward validation before any implementation. Short side
has no robust case.


---

## 14. Stop Loss at Weekly SMA(14) instead of 2*ATR (2026-12-30 follow-up)

Tested initial stop = weekly SMA(14) of close at signal bar for both LONG and
SHORT (52W extreme + weekly RSI crossover, proximity 3%, lags 0..52 and
new-extreme lag12). Logged in
data/execution/weekly_52w_extremes_sma_stop_10y.json.

Result: SMA14 stop fails across the board. Same-week lag 0 produces ZERO trades
because at a 52W low the SMA14 is above the next-open entry (and at a 52W high
it is below the entry), so the stop is on the wrong side of price and trades
are skipped. Non-zero lags have very low win rates (7-21%) and PF 0.2-0.8.

Selected comparisons (proximity 3%):

| Variant | Trades | Win % | PF | Exp R | Cap return 10y | Cap DD % |
|---|---:|---:|---:|---:|---:|---:|
| ATR stop: long lag12 (previous best) | 203 | 58.62 | 2.10 | +0.317 | +10.50% | 2.03 |
| SMA14 stop: long lag12 | 51 | 11.76 | 0.72 | -0.264 | -2.66% | 8.79 |
| SMA14 stop: short lag12 | 109 | 11.01 | 0.37 | -0.619 | -14.32% | 16.27 |
| SMA14 stop: both lag12 | 160 | 11.25 | 0.48 | -0.506 | -15.13% | 22.74 |
| SMA14 stop: long lag8 | 57 | 7.02 | 0.80 | -0.211 | -4.22% | 8.71 |
| SMA14 stop: short lag8 | 104 | 9.62 | 0.33 | -0.694 | -9.36% | 14.22 |
| SMA14 stop: both lag8 | 161 | 8.70 | 0.50 | -0.523 | -14.17% | 16.90 |
| SMA14 stop: long lag52 | 113 | 21.24 | 0.59 | -0.345 | -9.65% | 11.72 |
| SMA14 stop: union all 27 variants | - | - | <1 | negative | all negative | - |

Conclusion: keep the 2*ATR(14) stop; weekly SMA14 is too close / on the wrong
side for reversal entries and destroys the edge. No implementation.

---

## 15. Entry at Weekly Close + Recompute SL at SMA14 (2026-12-30 follow-up)

Entry changed to weekly CLOSE of the RSI crossover bar. Two interpretations of
"SL at SMA14" computed (proximity 3%, lags 0..52, LONG/SHORT/BOTH); logged in
data/execution/weekly_52w_extremes_close_entry_10y.json.

A) Price SMA14 SL: fails. Lag 0 has ZERO trades (SMA14 stop is on wrong side of
entry at 52W extremes); all variants PF < 0.85 and negative expectancy.

B) RSI SMA14 exit stop (exit when weekly RSI crosses back below SMA14 for long
or above SMA14 for short, weekly close; 2ATR sizing reference only):

- Long lag12 + RSI-SMA14 exit: 229 trades, win 39.30%, PF 1.97, exp +0.222R,
  totalR +50.92, 10L return +7.02%, DD 2.06%, sub-periods +0.120 / +0.377 / +0.249.
- Long lag8: 329 trades, PF 1.56, exp +0.150R, 10L -0.20%.
- Long lag52: 177 trades, PF 1.27, exp +0.069R, 10L +6.25%.
- Short lag0: 74 trades, PF 1.51, exp +0.140R, 10L +6.33%, DD 1.78%, all periods positive (small sample).
- Short lag12: PF 0.76, exp -0.098R; Both lag12 PF 0.97, exp -0.009R.

ATR stop remains slightly stronger for long lag12 (PF 2.10, +10.50%, DD 2.03%)
vs RSI-SMA14 exit (PF 1.97, +7.02%, DD 2.06%). No implementation; research only.

---

## 16. Scenario 2 (0.5% breakout) and Scenario 3 (2.0% breakout) across Timeframes

Rule: previous closed bar weekly/period RSI(14) crosses above/below SMA(14 of
RSI); current bar must break previous bar high + buffer% (long) or low - buffer%
(short); entry at trigger/open; SL at SMA14; max hold 12 bars; 10L rules;
returns logged in rsi_breakout_scenario2_multi_tf_10y.json and
rsi_breakout_scenario3_multi_tf_10y.json.

Price SMA14 stop fails across 1W/1D for both 0.5% and 2.0% buffers (all PF
0.17-0.82, large negative capital returns). Monthly long is mildly positive on
independent trades (PF 1.14-1.17) but the 10L book loses 15-16% and 2025-2026
is negative.

RSI-SMA14 exit (alternative): best independent variants are long-only:
- 0.5% buffer: 1W long PF 1.27/exp +0.082 (cap -4.88%); 1D long PF 1.13
  (cap -18.53%); 1M long PF 2.09/exp +0.280 (cap +0.66%, 53 trades).
- 2.0% buffer: 1W long PF 1.25/exp +0.077 (cap +2.49%); 1W both PF 1.02
  (cap +13.85%, independent exp +0.007); 1D long PF 1.22 (cap -21.91%);
  1M long PF 2.30/exp +0.323 (cap -1.55%, 53 trades).
All short-only variants are negative (PF 0.17-0.82). Every variant is negative
in 2025-2026 expectancy. Scenario 3 (2% buffer) reduces whipsaw trades vs 0.5%
but does not change the conclusion: neither scenario is robust or
implementation-ready.

---

## 17. Deep Research: Capturing Big Weekly RSI-Cross Movements (2026-12-30)

Dataset: adjusted NSE cash weekly bars for 214 active F&O symbols (stock_history),
entries 2016-01-01..2026-12-24; cost 0.11% per trade; big move = 26-week forward
MFE >= 15%. Results logged in data/execution/weekly_rsi_big_moves_research.json.

Key results (all / train 2016-21 / OOS 2022-26):
- base_cross: 17,062 trades, win 30.4%, avg +0.44%/trade, PF 1.11, big-move
  capture 11.0%.
- confirm2_trend50 (2-week RSI persistence + price on right side of 50W SMA,
  exit opposite RSI cross): 5,576 trades, avg +1.76%, PF 1.54, capture 12.2%;
  OOS PF 1.51.
- confirm2_trend50_exit2 (exit after 2 closes opposite RSI): 4,612 trades,
  avg +2.67%, PF 1.64, capture 17.9%; OOS PF 1.68.
- **confirm2_trend50_sma20exit** (exit on weekly close crossing 20W SMA):
  3,947 trades, win 34.8%, avg **+4.96%/trade**, PF **2.15**, big-move rate
  53.1%, avg big-move net **+14.73%**, capture **22.3%**; train PF 2.07/avg
  +4.75%, OOS PF 2.23/avg +5.16%. Best and stable across train/OOS.
- confirm2_trend50_adx20: avg +2.00%, PF 1.62, capture 10.7% (ADX reduced capture).
- cooldown8 with trend/filter: avg +1.82%, PF 1.54, capture 13.4% (cooldown helps
  whipsaw but caps big-move capture).

Research conclusion: big moves are best captured by (1) wait for the RSI cross
to persist 2 weekly closes, (2) trade only with the 50-week trend, (3) exit only
when weekly close crosses the 20-week SMA instead of every RSI recross. RSI cross
is the trigger, not the exit. Not yet tested under 10L concurrency/sizing;
research-only, no live wiring.

---

## 18. Broad-Universe Confirmation of Big-Move Rule (2026-12-30)

Universe: equity_master active NSE cash stocks minus ETF registry = 2,652 symbols
(218 F&O + 2,434 non-F&O); adjusted stock_history weekly 2016-01-01..2026-12-24;
cost 0.11%/trade; 2,000 bootstrap resamples. Results:
data/execution/weekly_rsi_big_moves_all_stocks.json.

Champion = confirm2_trend50_sma20exit: 2-week RSI persistence + 50-week trend
filter + exit on weekly close crossing 20-week SMA.

| Metric | Champion | base_cross |
|---|---:|---:|
| Trades | 29,886 | 125,877 |
| Win rate | 33.58% | 30.61% |
| Avg net/trade | +4.497% | +0.856% |
| PF | 1.75 | 1.17 |
| Bootstrap 95% CI mean | +3.90% .. +5.10% | +0.64% .. +1.13% |
| Trimmed 1% avg net | +1.938% | -0.298% |
| Symbols positive | 66.2% | 57.9% |
| Median symbol sum | +27.54% | +23.28% |
| F&O subset (218) | PF 2.15, avg +4.96% | PF 1.11, avg +0.44% |
| Non-F&O subset | PF 1.70, avg +4.43% | PF 1.18, avg +0.92% |
| Train 2016-21 | PF 2.13, avg +6.98% | PF 1.27, avg +1.41% |
| OOS 2022-26 | PF 1.41, avg +2.44% | PF 1.08, avg +0.40% |

Champion yearly avg net %/PF: 2016 +1.99/1.31, 2017 +5.69/2.06, 2018
+1.28/1.21, 2019 -0.36/0.95, 2020 +16.59/3.35, 2021 +17.58/4.34, 2022
-0.78/0.88, 2023 +14.16/3.97, 2024 -0.32/0.96, 2025 +0.43/1.08, 2026
+0.04/1.01. Broad-universe recent 3 years is near-flat; the F&O 214-symbol
subset earlier showed OOS 2022-26 PF 2.23 / avg +5.16%, so liquidity/universe
matters. Confidence is high that the historical pattern is real across the
broad market (CI excludes zero, survives trimming, consistent F&O/non-F&O),
but current broad-universe edge is weak and needs a liquid universe + 10L
portfolio/paper validation before any implementation. Survivorship bias
(active stocks only), illiquid microcaps, and additive trade returns remain
caveats.

---

## 19. Champion Rule on a Second Random 10 Stocks — Real Results (2026-12-30)

Universe: active F&O symbols excluding previous 10; random.sample(seed=20261231, 10):
ABCAPITAL, APLAPOLLO, FORTIS, GLENMARK, GMRAIRPORT, LAURUSLABS, PAGEIND,
SAGILITY, TATACONSUM, VOLTAS. Period entries 2025-12-26..2026-12-24, data to
2026-12-29. Rule: 2-week RSI(14) persistence + 50W SMA trend filter, entry at
confirmation close, exit on weekly close crossing 20W SMA, no cooldown, 0.11%
round-trip cost, Rs 1L sleeve per stock compounded. File:
data/execution/champion_random10_seed20261231_last1y.json.

Result: 25 trades, 6 wins. Mark-to-market (4 open positions at 2026-12-29):
ending Rs 10,84,071, +Rs 84,071 (+8.41%). CLOSED trades only (21 trades,
3 wins): ending Rs 9,04,374, -Rs 95,626 (-9.56%). The entire positive MTM is
driven by open positions: LAURUSLABS long +152.74% (entry 1135.75 on 2026-04-17,
MTM 2871.70 on 2026-12-29, no split/bonus, only dividends in ca_info), GLENMARK
open long +25.38%, PAGEIND open short +5.81%, ABCAPITAL open long -4.78%.
Worst names: VOLTAS -33.28% (5 trades, 0 wins), SAGILITY -25.52% (5 trades,
0 wins), APLAPOLLO -21.66%. Win rate 6/25 = 24%; closed-only win rate 3/21.
Confirms champion rule is right-tail dependent and not yet a validated 10L
portfolio strategy.

---

## 20. External Script Test: rsi-cross/weekly_momentum_test.py (2026-12-30)

Tested D:/Projects/rsi-cross/weekly_momentum_test.py on a prepared data_daily
folder (scripts/prep_weekly_momentum_test_data.py): 218 active F&O symbols,
adjusted cash daily 2010-2026 from stock_history, NIFTY 50 (^NSEI) benchmark,
_monthly F&O bhavcopy membership approximation (168 snapshots, 438 episodes).
Weeks 886 (2010-01-08..2026-12-25); dev 2011-05-27..2024-12-27 (710 weeks),
holdout 2025-01-03..2026-12-25 (104 weeks, NOT opened because dev gate failed).

Data repair: stock_history had unadjusted split/demerger discontinuities
(JSWSTEEL 2017-01-04, KARURVYSYA 2016-11-17, SOLARINDS 2016-07-13, SIEMENS
2025-04-07, VEDL 2026-04-30, ADANIENT 2015-06-03, IDEA 2019-03-29 rights,
BRITANNIA 2010-03-08 bonus deb). Prep script back-adjusted pre-event OHLC and
inverse-adjusted volume. Before repair rule 1 showed -92% total return; after
repair +82.8%, showing unadjusted splits severely distort the test.

Development results (gate: trades>=30, total return>0, p_vs_random<0.0125,
sum_without_top3>0):
- 1_relative_strength: 84 trades, win 46.4%, total +82.8%, DD -87.7%,
  sum_without_top3 +2.29, p=0.260 -> FAIL.
- 2_squeeze_breakout: 105 trades, win 40.0%, total +118.0%, DD -70.7%,
  sum_without_top3 -0.74, p=0.179 -> FAIL (top-3 symbols carry all).
- 3_volume_breakout: 47 trades, win 38.3%, total +216.4%, DD -68.6%,
  sum_without_top3 -1.26, p=0.022 -> FAIL (not < Bonferroni alpha; ADANIENT
  single trade +856% dominates).
- 4_trend_pullback: 74 trades, win 33.8%, total +67.8%, DD -75.9%,
  sum_without_top3 -2.06, p=0.197 -> FAIL (INDHOTEL/RECLTD dominate).
All four FAIL development; holdout remains unopened per script protocol.
Outputs: D:/Projects/rsi-cross/weekly_results/{summary.csv,trades.csv,verdict.txt}.
Caveats: survivorship bias (current active F&O only), month-end membership
approximation, same-week-close execution, no margin/stop model for short
losses >100%, p-value is on mean trade return not compounded portfolio return.

---

## 21. Live Filter-Combination Screen on F&O Universe (2026-12-30 11:56 IST)

Snapshot: data/execution/live_snapshot_20261230_1155.json (NSE MCP live quotes,
all 218 active F&O symbols; NIFTY 50 25,260.5 -0.06%, above 40W/50D/200D).
Script: scripts/live_filter_combinations.py; results:
data/execution/live_filter_combinations_20261230.json. 217 symbols used
(ICICILIFE skipped, insufficient history); 49 stale symbols patched with
yfinance recent bars except 4 one-day stale (RBLBANK, SBILIFE, SOLARINDS, SRF).

Twelve combos tested (7 long, 5 short) over weekly trend, RSI persistence,
daily momentum, relative strength rank, volume pace, squeeze, pullback, 52W
high/low proximity and ATR. Long multi-combo names: ANANDRATHI, INDHOTEL,
KALYANKJIL, KOTAKBANK, NYKAA, PHOENIXLTD (4 each); 360ONE, ACUTAAS, HDFCAMC,
HINDPETRO, KFINTECH, MOTILALOFS, NAVINFLUOR, UNOMINDA, ZYDUSLIFE (3 each).
Short multi-combo: NATIONALUM (4), KEI (3), many with 2.

Consensus long filter (>=3 long combos, daily RSI 50-68, weekly RSI 50-72,
above 20D/50D/50W, volume pace>=1.0, within 5% of 52W high, ATR<=3.5%) gave
6 names: INDHOTEL (score 94.4), 360ONE (92.2), MOTILALOFS (89.2), ACUTAAS
(88.9), NYKAA (84.2), ZYDUSLIFE (81.2). Extended/overbought names excluded:
DIVISLAB (weekly RSI 83.3), ATHERENERG (72.0, +67.5% over 50W), NAVINFLUOR
(75.4), SONACOMS (74.3). Short filter hits are counter-regime (NIFTY bullish)
and mostly near 52W lows with weekly RSI ~29-39 (bounce risk). Research screen
only, intraday partial bars, not a validated strategy and not wired to orders.

---

## 22. Rs 10L Portfolio Walk-Forward: Weekly RSI Big-Move Champion Rule (2026-12-30)

Engine: engines/backtest/weekly_rsi_portfolio.py; runner: scripts/validate_weekly_rsi_portfolio.py.
Universe: 214/218 active F&O symbols with weekly history 2014-2026 (warmup 60 weeks).
Rules: 2-week weekly RSI(14) persistence above/below SMA(14 of RSI), 50W SMA trend
filter, entry next week open, exit next week open after weekly close crosses 20W
SMA, 104-week cap; Rs 10L capital, 0.5% risk/trade (risk ref 20W SMA, min 1%),
max 3 positions, max 1.5% open risk, max 20% notional, 11 bps round-trip,
next-week-open execution, no leverage.

Results (data through 2026-12-29):
- Full 2014-2026: end Rs 11,37,716.59 (+13.77%), CAGR 1.00%, max DD -11.08%,
  weekly Sharpe 0.16, 117 trades, win 35.04%, PF 1.34, net Rs 1,37,716.58.
- Train 2016-2021: +13.77%, CAGR 2.17%, PF 1.55, 57 trades, win 35.09%.
- OOS 2022-2026: +0.37%, CAGR 0.07%, PF 1.09, 60 trades, win 35.0%, net
  Rs 16,270.93, max DD -7.23%.
- NIFTY benchmark: full +232.5% (11.57% CAGR), train +128.3% (14.8% CAGR),
  OOS +41.89% (7.29% CAGR).
VERDICT: FAIL economic hurdle (positive but far below NIFTY/12% hurdle; OOS
essentially flat). Research only; no paper/live wiring. Files:
data/execution/weekly_rsi_portfolio_validation/{summary.json,equity_curve.csv,trades.csv}.
