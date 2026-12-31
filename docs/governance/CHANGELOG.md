# CHANGELOG

## 2026-12-31 - ENGINE MIGRATION PHASES 1-6 (55 ENGINES VERIFIED; PHASES 3-7 COMPLETE)

- **Phase 7 final verification completed:** 55/55 ledger rows VERIFIED with evidence,
  compiling engines and no BOM; migration suites pass (24 Veda P13 tests, 18 service
  post-gate, 49 Phase 6/guardrail tests); full-suite baseline 1,917 passed / 7 failed,
  of which 4 Veda failures were fixed and retested and 3 remaining failures are
  unrelated/pre-existing.

- **Phase 6 cleanup completed (11 engines VERIFIED):** deleted stale backup/0-byte/dead
  legacy classifier files; stripped UTF-8 BOM from `financial_results_engine.py` and
  `wealth_governance.py`; `classification_refresh_engine.py` writes derived NIFTY 50
  snapshot (raw untouched), preserves fields missing from v4, and fails closed on
  unavailable nselib index config. Tests: 40 passed.

- **Phase 5 completed (8 engines VERIFIED):** added `research/platform/store.py`
  (atomic `next_id` upsert+RETURNING, PostgreSQL advisory lease lock,
  `delete_core_knowledge`), `knowledge/review_service.py` (per-path approval lock +
  unique-temp atomic replace), `research/platform/promotion.py` (staged atomic file
  transaction + atomic rollback), and extended `research/platform/service.py`
  (prompt-injection-flagged supporting sources block promotion via preflight P13 while
  ingestion flags and sanitizes content as data; failed promotion restores DB core rows
  and docs). Tests: 36 targeted passed plus Veda security/integration/P009/P010 24
  passed; all 4 post-gates clean.

- **Phase 4 completed (8 engines VERIFIED):** added `accumulation_model` (refuses
  snapshot training; multi-date panel guard; chronological sort), `bull_run_model`
  (same guard; 6-class probability alignment by `classes_`), `forward_return_model`
  (sort labels by `ref_date` before TimeSeriesSplit), `insider_trade_engine` (truthful
  30-day and 90-day windows; *_30d columns no longer 90-day aliases). Tests:
  `test_phase4_models_insider.py` 5 passed; all 4 post-gates clean.

- **Phase 3 completed (19 engines VERIFIED):**
  - Added verification gates for `price_momentum_engine`, `bull_run_probability_engine`,
    `fno_engine`, `sector_flow_score_engine` (ASCII logger/print cleanup),
    `sector_rotation_intelligence_engine` (existing contract suite).
  - Added verification gates for all 8 risk engines: `factor_model_engine`,
    `monte_carlo_engine`, `multi_factor_risk_adapter`, `multi_factor_risk_engine`,
    `portfolio_risk_engine`, `risk_engine_mode`, `risk_reconciliation`,
    `stress_test_engine` (no logic changes required; contracts locked).
  - New tests: `tests/test_phase3_remaining_contracts.py` 6 passed; existing
    `tests/test_sector_rotation_contract.py` 7 passed; existing
    `tests/test_multi_factor_risk_engine.py` and `test_risk_engine_mode_gate.py` passed.
  - All 13 new post-gates passed with zero errors/warnings; evidence in
    `docs/governance/migration_evidence/phase3_remaining_*_verification.md`.

- **Phase 5 chat safety (VERIFIED):** `ai/chatbot/chat_engine.py`: removed the personal
  Kundli `verbatim=True` path that skipped `sanitize_reply()`; all successful replies now
  pass the output safety scan (prompt leak -> safe fallback). Tests:
  `test_chat_engine_kundli_safety.py` (3) + existing chat engine suite = 12 passed.

- **Phase 5 intent router (VERIFIED):** `ai/chatbot/intent_router.py`: `_contains_birth_info`
  now requires a birth/kundli cue (no dated-market KUNDLI misroutes); research intent
  requires explicit phrase/imperative (no past-tense triggers); KUNDLI prompt softened
  (removed "astronomically precise"/"NEVER say you cannot generate" claims, added
  heuristic/non-medical-legal-financial boundary). Tests: `test_intent_router_migration.py`
  (4) + existing conversational access suite passed.

- **Phase 6 cleanup (VERIFIED):**
  - `education/m001_existing_education_logic_inventory.py` and
    `marriage/m001_existing_marriage_logic_inventory.py`: `ROOT` fixed from `parents[3]`
    (one level above repo) to `parents[2]`; default inventory now scans repo root and
    writes under repo `docs/current-state/`; education print lines ASCII-only.
    Tests: `tests/test_inventory_root_fix.py` (2) + existing marriage suite (6) = 8 passed.

- **Phase 4 additional engines (VERIFIED):**
  - `trade_conviction_engine.py`: sector/valuation/management/conviction scoring aligned
    to current producer labels; latest sector snapshot; F&O symbol dedupe; empty guard.
    Tests: `test_trade_conviction_migration.py` 4 passed.
  - `backtest_engine.py`: unelapsed horizons return None (no stale close); label screen
    disabled with explicit look-ahead error; momentum enters next session. Tests:
    `test_backtest_engine_migration.py` 5 passed.

- **Additional Phase 3 / Phase 5 engines (VERIFIED):**
  - `sector_capital_flow_engine.py`: absent platform sectors now get NaN attributed flows
    when the F&O row is missing (0.0 only when F&O values exist), consistent with present
    sectors; ASCII output.
  - `ai/research/platform/service.py`: runtime budget uses monotonic elapsed time (no
    static start clock); promotion preflight P1 rejects BLOCKED candidates; P9/P10/P12 are
    computed checks instead of hardcoded True. New test `test_research_platform_budget_guard.py`
    plus existing promotion/runtime suites: 18 passed.

- **Phase 3 additional engines (VERIFIED):**
  - `key_levels_engine.py`: `_period_ohlc` uses current bucket when data reaches period end
    (weekly/monthly pivots no longer one period stale); missing ATR fails closed (symbol
    skipped, no 2% price fallback).
  - `participant_acquisition_engine.py`: cfg-derived paths; `_safe_float` NaN for
    missing/invalid values; narrow unavailable-error classifier (no more "nse"/"available"
    holiday masking); recovery queue merges/dedupes existing entries; ASCII logs.
  - `participant_flow_engine.py` / `participant_intelligence_engine.py`: cfg-derived
    paths, ASCII-safe logger/print output.
- **Tests for new engines:** key_levels 4, participant acquisition 7, participant flow 2,
  participant intelligence 2; ledger now 18 VERIFIED rows.

- **Phase 2 remaining engines (VERIFIED):**
  - `stock_history_builder.py`: CA lookup refreshed per run; non-standard files and
    mtime fallback removed; manifest advances on empty pending; full rebuild replaces
    stale rows per symbol (no pre-delete) and removes obsolete symbols after writes.
  - `nse_fno_acquisition_engine.py`: raw never deleted/overwritten (valid skipped even
    with force, corrupt left untouched); recovery queue written atomically; reports and
    validation cache moved to `reports/fno_acquisition` and cache dir.
  - `nse_corporate_actions_acquisition_engine.py`: atomic master/derived/acquisition-log
    writes; true new-record counts (key diff vs previous year file); 1s inter-year rate
    limit; log moved to `reports/corporate_actions`; legacy SPLT/FRM parser fix preserved.
- **Phase 3 (VERIFIED):** `technical_engine.py`: per-symbol `data_as_of_date` +
  `is_stale` columns; RSI zero-loss=100/flat=50; uses `cfg.ADJUSTED_EQUITY_DIR`.
- **Phase 4 (VERIFIED):** `feature_engineering.py`: label maps aligned to live producer
  values (FNO OI, rotation, valuation, trend), latest sector snapshot only, FNO dedupe.
  `backtest/metrics.py`: per-trade Sharpe/Sortino (no fake annualisation), PF None when
  no losses, max drawdown None when overlapping/undated, total/dropped trade counts.
- **Phase 5 (VERIFIED):** `ai/attachments/service.py`: server-only hydration; client
  excerpt never enters prompt; missing key warns re-upload.
  `ai/research/platform/external_providers.py` + `security.py`: DNS resolution SSRF
  check, manual redirect loop revalidating each hop, bounded streamed fetch, sanitized
  DDGS passage.
- **Consolidated tests:** 167 passed across guardrails + 14 engine migration suites.
  Ledger: 14 VERIFIED rows in `docs/governance/MIGRATION_LEDGER.csv`.

## 2026-12-31 - ENGINE MIGRATION PHASE 1-2 (SAFETY CONTAINMENT + RAW IMMUTABILITY)

- **Migration guardrails added:** `docs/governance/MIGRATION_GUARDRAILS.md`,
  `scripts/check_migration_guardrails.py`, `docs/governance/MIGRATION_LEDGER.csv`,
  `docs/governance/MIGRATION_CARD_TEMPLATE.md`,
  `tests/guardrails/test_migration_guardrails.py` (9 tests), wired into
  `.githooks/pre-commit`. Guardrail audit report: `docs/audits/ENGINE_AUDIT_2026-12-30.md`.
- **Phase 1 safety containment (VERIFIED):**
  - `engines/execution/order_manager.py` (+ `backend/routers/execution.py`): live order
    routing locked behind `VEDA_LIVE_TRADING_ENABLED=1` + governed
    `data/execution/live_trading_gate.json` (PASSED, validated_on, evidence, all
    strategies PASS); API config returns effective paper_mode and HTTP 409 for live toggle.
  - `engines/execution/risk_engine.py`: pre-trade checks fail closed on missing
    portfolio value/holdings/cash/pending data; position, sector, cash caps always enforced;
    `order_manager` reads real sector exposure/cash from `portfolio_intelligence.csv`,
    validates order inputs, rejects paper MARKET orders without LTP.
  - `engines/execution/dhan_order_adapter.py`: fixed constructor to
    `dhanhq(DhanContext(...))`; constructor requires open live gate; validation before
    client call; status uses traded average price; tests with fake client.
  - `engines/ops/backup_runner.py`: explicit backup target must be absolute, match
    `FII_DII_BACKUP_TARGET`, and be outside the repo; invalid target exits 2 without spawn.
- **Phase 2 data foundation (VERIFIED):**
  - `engines/acquisition/nse_equity_acquisition_engine.py`: raw bhavcopy is immutable
    (existing valid skipped even with force; corrupt files never deleted; new downloads
    staged in cache then atomic replace); ISIN fill writes cache overlay
    (`CACHE_DIR/equity_isin_overlay/YYYY`) only; validation cache and reports moved to
    cache/reports dirs with atomic CSV writes.
  - `engines/analytics/price_adjustment_engine.py`: adjusted CSV/parquet, sanity and
    validation report writes are atomic; `--full` recomputes in place without deleting
    `adjusted_equity/` (no rmtree).
- **Tests:** execution suites 25 passed (`tests/test_execution_live_gate.py`,
  `test_risk_engine_fail_closed.py`, `test_dhan_order_adapter.py`), backup runner 7,
  acquisition schema + raw guard 10, price adjustment atomic 3. All six engine gates
  recorded VERIFIED in `docs/governance/MIGRATION_LEDGER.csv` with evidence under
  `docs/governance/migration_evidence/`.
- **Committed:** engine migration changes committed for user review; no live trading
  enabled, all strategies remain `UNCALIBRATED / PAPER ONLY`.

## 2026-12-30 - CORE DATA INTEGRITY + WEEKLY RSI PORTFOLIO VALIDATION + OPS DEBT

- **Corporate-action parser fix (legacy SPLT/FRM wording):**
  `parse_adjustment_factor` now normalises `SPLT` -> `SPLIT` and `FRM` -> `FROM`
  before matching, so 13 legacy face-value-split subjects (JSWSTEEL 2017,
  KARURVYSYA / SOLARINDS 2016, etc.) now produce `adjustment_type=SPLIT` and
  exact factors instead of NaN. `nse_corporate_actions_derived.csv/.parquet`
  refreshed. Tests: `tests/test_corporate_actions_refresh.py` 70 passed.
- **Repaired split discontinuities in historical data:** rebuilt adjusted
  bhavcopy for 1995-2017 through `price_adjustment_engine` and repaired 13
  `stock_history` symbols via `scripts/repair_missing_split_adjustments.py`
  (pre-ex-date OHLC multiplied by factor, volume inverse-adjusted; PG mirror
  synced). Verified report in `data/execution/split_adjustment_repair_report.json`.
- **Data freshness:** `scripts/stock_history_builder.py` incremental refresh
  applied the pending 2026-12-28/29 adjusted bhavcopy sessions to the cache
  (manifest updated from 2026-12-24).
- **Strategy validation (new engine):** `engines/backtest/weekly_rsi_portfolio.py`
  + `scripts/validate_weekly_rsi_portfolio.py` validate the champion weekly RSI
  big-move rule at Rs 10L portfolio level (0.5% risk/trade, max 3 positions,
  20% notional cap, 11 bps round-trip, next-week-open execution, 2016-2026).
  Result: **FAIL** economic hurdle - full period +13.77% total / 1.00% CAGR /
  -11.08% max DD / PF 1.34 / 117 trades; OOS 2022-2026 +0.37% (0.07% CAGR,
  PF 1.09) vs NIFTY +232.5% full (11.57% CAGR) and +41.89% OOS (7.29% CAGR).
  Research only; no paper/live wiring.
- **Backup ops fix:** `backup.ps1` default target no longer points at removed
  `F:`; uses `$env:FII_DII_BACKUP_TARGET` or `D:\Projects\fii-dii-backups` and
  now preflights free space (fails closed if the full ~30 GB NSE archive does
  not fit; local fixed disks currently have ~11-12 GB free).
- **Known test debt cleared:** `test_market_freshness_contract.py` now uses a
  deterministic `updated_override`; API contract baseline regenerated
  (210 paths / 226 operations) and `test_api_contract_baseline.py` updated;
  both suites 8 passed.
- **News surface:** `/api/news` now returns explicit `state` (`OK` / `NO_NEWS`)
  and `message`, with a shorter 2-minute retry cache for empty feed results;
  tests `tests/test_news_no_news_state.py` 2 passed.
- **New portfolio tests:** `tests/test_weekly_rsi_portfolio.py` 2 passed.

## 2026-12-29 - GLOBAL-BROKERS-SECTION-AND-DELTA-EXCHANGE-CONNECT

- **Settings  Broker Integration  Global Brokers:** added a separate, extensible
  **GLOBAL BROKERS** section below the Indian broker table (separate list/state,
  ready for future foreign brokers). Currently lists **Delta Exchange India**
  (crypto derivatives: perpetuals/futures/options) with its own row/action and
  connect panel.
- **Backend Delta Exchange integration:** `engines/broker/rest_brokers.py` adds
  provider `delta-exchange` using the official Delta Exchange India REST API
  (`api.india.delta.exchange`, optional testnet `cdn-ind.testnet.deltaex.org`):
  HMAC-SHA256 signed read-only GET requests to `/v2/wallet/balances` and
  `/v2/positions/margined`; API key + secret stored in encrypted
  `broker_api_auth.json` (no daily session expiry, secret never returned);
  positions mapped to `Position(exchange="DELTA", segment="CRYPTO_DERIVATIVES")`;
  no order/cancel/transfer endpoint exists. Provider fabric manifest
  `delta-exchange` registered (`POSITIONS`, `FUNDS`). Full sync integration via
  existing `RestBrokerAdapter`/multi-broker snapshot pipeline.
- **Frontend:** `ApiProviderId`/`API_PROVIDER_UI` extended with
  `delta-exchange` (API key, API secret, environment select india_prod/testnet);
  select-field support added to `ApiConnectPanel`; Global Brokers table and
  tests (`SettingsPage.test.tsx` 18 passed; `tsc -b` clean).
- **Note:** Delta's hosted MCP (`mcp.delta.exchange/mcp`) requires an
  allowlisted client-metadata app registration (not the read-only API path used
  here). Delta docs state account-read endpoints may require a key with account
  read/Trading permission; create a dedicated key and whitelist your IP.
  Backend test: `tests/test_rest_brokers.py` 6 passed.

## 2026-12-29 - REPLAY-ACTUAL-LOT-QTY-ASYNC-JOB-AND-TIMEOUT-FIX

- **Qty correction (user-raised):** replay previously used a fixed **qty=100 proxy**
  for every symbol — not real contract quantities. `playbook_replay.py` now maps
  each symbol through `fno_intelligence.contract_id` -> latest F&O bhavcopy
  `FinInstrmId` -> `NewBrdLotQty`: **218/218 stock-futures symbols mapped**, 99
  distinct lot sizes from **20 to 71,475** (e.g. ACUTAAS 150, VEDOL 1150, RELIANCE 500,
  DIXON 50, BEL 1425, ICICIBANK 700). Replay uses **actual lot size, 1 lot/trade**
  (`qty_mode = actual_fno_contract_lot_size_1_lot`); explicit `qty` remains an
  optional override only for tests/API experiments. Frontend no longer sends
  `qty: 100`; UI shows actual lot-size mode + qty per replay trade.
- **Corrected full replay P&L:** R metrics unchanged because backtester R is
  qty-independent: 3,023 trades, 32.98% win, -191.398R total, -0.063R expectancy,
  PF 0.85, max DD 197.012R. **Net P&L with actual F&O lots = -₹1,080,093.99**
  (not -₹783,197.90 from the invalid fixed-100 proxy). On ₹10L capital this is
  >100% loss in aggregate 1-lot terms; at 0.5% risk/R it is ~-95.7% and max DD
  ~-98.5% — confirms the strategy is unusable as-is.
- **Run 5m Replay timeout fix:** full 218-symbol replay can take minutes under
  load; added async job endpoints `POST /api/futures-playbook/replay/start` +
  `GET /api/futures-playbook/replay/jobs/{job_id}`, background daemon thread,
  bounded in-memory job registry. Frontend now starts the job and polls every 2s
  until done/failed (no 45s request timeout); displays status and result. Sync
  `POST /replay` kept for API/subset callers with 300s timeout.
- **Backtester performance:** vectorized per-session VWAP + numpy group loops in
  `run_orb_vwap_backtest` (all 6 backtester tests pass; 27 focused backend tests
  pass). `startPlaybookReplay`/`fetchReplayJob` added to client; UI replay lab
  polls job; tests updated.
- **Tests:** backend 27 passed (`test_playbook_replay`, `test_intraday_futures_backtest`,
  `test_playbook_confirmation`, `test_futures_playbook_paper`); frontend
  `FuturesPlaybookPage.test.tsx` 9 passed; `tsc -b` clean; `vite build` pending/final.

## 2026-12-29 - FULL-218-5M-BACKFILL-COMPLETE-AND-NEGATIVE-REPLAY-VERDICT

- **Backfill completed:** 5m, `days=93` (~63 sessions), all 218 F&O stock symbols
  via HDFC Sky: **211/213 script run + 5 skipped + manual M&M/GVT&D recovery = 218/218**;
  **993,011 bars, 26 MB store**, 217 symbols at 63 sessions + ICICILIFE 46 (recent
  listing), `failed=0`; progress JSON patched with `manual_recovered`. M&M/GVT&D
  fixed by URL-encoding `&` in HDFC `getCandleData` (also in provider tests).
- **Loader/derive performance fix:** `load_intraday_bars` now uses one multi-file
  pyarrow read (218 files: 179.7s -> 4.4s); `derive_rel_volume` vectorized with
  integer group keys (55.1s -> 2.7s); `list_intraday_coverage` uses one column-
  projected multi-file read + mtime-keyed in-memory cache (~10s first call, warm
  instant).
- **Full replay result (default ORB+VWAP, vwap_exit true, qty 100, slippage 3 bps,
  fee 5 bps, 2026-09-28..2026-12-29, cash-equity `equity_proxy`):**
  **3,023 trades, 997 wins / 2,026 losses, 32.98% win rate, -191.398R total,
  -0.063R expectancy, PF 0.85, max drawdown 197.012R, net -₹783,197.90**;
  exits 410 T2_HIT / 253 STOPPED / 556 SQUARE_OFF / 1,804 VWAP/MANUAL_CLOSED;
  1,609 long / 1,414 short. **Negative expectancy — strategy NOT validated;
  do not paper-trade/live-wire current defaults.** Needs recalibration/redesign
  on actual futures bars + OI for a positive out-of-sample edge.
- **Confirmation gate (same session):** new `playbook_confirmation.py` enforces
  5m ORB breakout + VWAP side + RVOL >= 1.5x before ARMED -> OPEN; missing bars
  fail closed; snapshot persisted on trade; UI shows `confirm: STATUS`; tests
  5 + 11 paper + 9 frontend passed, 21 backend focused passed.
- **Docs synchronized:** PROJECT_MASTER_STATE, MASTER_CHECKLIST, MASTER_ROADMAP,
  MODULE_REGISTRY, EXECUTION/DATA docs, DATA_CONTROL_BACKFILL_PROGRESS,
  phase_list.csv, README updated with both backfill completion and negative
  replay verdict.

## 2026-12-29 - INTRADAY-CONFIRMATION-GATE-ARMED-TO-OPEN

- **Confirmation gate:** new `backend/services/playbook_confirmation.py` evaluates
  the local 5m session bars before a paper trade can move `ARMED -> OPEN`:
  first-15m opening range breakout, session VWAP side, and latest time-of-day
  relative volume >= 1.5x (configurable). Missing/insufficient bars fail closed
  (`DATA_UNAVAILABLE` / `INSUFFICIENT_BARS`); blocked entries remain ARMED with
  an audited `confirmation` snapshot (`checks`, `vwap`, `or_high/low`, `rel_volume`,
  `reasons`) and a deduplicated journal note. Trigger crossings with missing
  confirmation no longer open or silently disappear.
- **Paper Book integration:** `confirm_paper_entry` called on every ARMED mark;
  `create_paper_trade` initializes `confirmation: null`; guards expose
  `require_intraday_confirmation`, `confirmation_min_rel_volume`,
  `confirmation_or_minutes`; UI open-trade row shows `confirm: <STATUS>`.
- **Tests:** new `tests/test_playbook_confirmation.py` 5 tests (confirmed, low-RVOL
  block, short/vwap/orb block, waiting-trigger/missing/wrong-day/insufficient bars,
  config threshold); `tests/test_futures_playbook_paper.py` 11 tests including gate
  block-then-confirm lifecycle; frontend `FuturesPlaybookPage.test.tsx` 9 passed;
  `tsc -b` clean. Backfill remained in progress during development (203/213 at
  19:18 IST, 2 failed; details after completion).

## 2026-12-29 - 5M-60-SESSION-BACKFILL-STARTED-ALL-218-SYMBOLS

- **Broker intraday lookback expanded:** `engines/broker/mcp_intraday.py` provider
  fetchers (`_fetch_hdfc`, `_fetch_kite`, `_fetch_indmoney`) and
  `fetch_intraday_bars` now accept optional `days`; `ingest_broker_mcp_intraday`
  passes it through; `POST /api/futures-playbook/replay/ingest` accepts
  `days` (1-400). Tested VEDL 5m `days=93` via HDFC Sky: **4,562 bars / 63 sessions**
  (`2026-09-28`..`2026-12-29`, `equity_proxy`).
- **Resumable batch script:** added `scripts/backfill_intraday_5m.py` (skips symbols
  with sessions >= `--min-sessions`, thread pool workers, atomic progress JSON,
  safe re-run). Background backfill started 29 Dec 18:11 IST for all **218 F&O
  symbols** (`days=93`, workers 6, PID 33700, log `logs/intraday_backfill_5m.log`,
  progress `data/execution/intraday_backfill_progress.json`).
- **HDFC `&` symbol fix:** `_fetch_hdfc` retries URL-encoded symbol when raw
  `getCandleData` returns empty (for example `M&M` -> `M%26M`); recovered `M&M`
  manually via HDFC Sky (`4,562 bars / 63 sessions`) after the batch marked it failed.
- **Dhan fallback status:** Dhan MCP account `dhan` (MAIN) is connected and
  `search_agent_tool` works (`M&M` -> securityId `2031`), but
  `historical_data_agent_tool(action="intraday")` returns only a short summary +
  last 5 candles (not full OHLCV arrays; 375 data points -> 511 chars of text), so
  it cannot feed the replay store. Using the Dhan MCP OAuth token against Dhan
  REST `api.dhan.co` returns 401 `DH-901`; the separate configured Dhan Data API
  token is expired / `data_plan=DEACTIVE` (`AUTH_FAILED` on probe). Dhan full-history
  fallback therefore requires an active Dhan Data API token/plan (or a Dhan MCP
  full-array mode); HDFC remains the working intraday source and the `&` encoding
  fix recovered `M&M` via HDFC.
- **Tests:** `test_playbook_replay.py` updated for `days` passthrough + validation;
  `test_playbook_replay.py` + `test_futures_playbook_paper.py` 15 passed;
  `test_mcp_intraday.py` + `test_playbook_replay.py` 13 passed after `days`
  backward-compatible provider-call fix.
- **Note:** bars remain cash-equity `equity_proxy`; futures-contract bars + OI still
  pending; replay results will be refreshed after backfill completes.

## 2026-12-29 - HDFC-SKY-INTRADAY-INGEST-AND-FIRST-REPLAY

- **Broker intraday connection live:** connected providers include `dhan`,
  `dhan-SKHUF`, `hdfc-sky`; `hdfc-sky` serves intraday 5m bars via the broker-MCP
  chain. `POST /api/futures-playbook/replay/ingest` for VEDL 5m saved **375 bars /
  5 sessions** (2026-12-22..29, source `broker_mcp:hdfc-sky:equity_proxy`), then
  current 6 playbook symbols and 25 top-turnover stock-futures symbols were ingested:
  **31 symbols, 11,625 5m bars, 5 sessions** in `data/intraday/futures/<SYMBOL>/5m.parquet`.
- **First replay results:** default ORB+VWAP (`vwap_exit=true`, qty 100, slippage
  3 bps, fee 5 bps) across 31 symbols: **35 trades, 12 wins / 23 losses, 34.29% win
  rate, +0.373R total, +0.011R expectancy, PF 1.03, max drawdown 6.755R, net
  ₹9,877.75**. Variant `vwap_exit=false`: **-1.507R total**, PF 0.91, max DD 9.215R,
  net ₹7,946.38. Exits (default): 5 T2_HIT, 3 STOPPED, 9 SQUARE_OFF, 18 VWAP_MIN_CLOSED.
  Result saved to `data/execution/playbook_replay_last.json`; `GET /replay` returns
  31-symbol coverage + last replay.
- **Honest boundary:** bars are cash-equity `equity_proxy`, not futures contract bars
  with OI; only 5 sessions and 31/218 F&O symbols. First replay is **weak/inconclusive**
  (slight positive expectancy, profit factor ~1.0, large drawdown relative to return);
  no live orders. Next: futures-contract intraday feed + OI, longer history/full
  universe walk-forward, intraday confirmation gate, 4-8 week paper calibration.
- **Docs synced:** PROJECT_MASTER_STATE snapshot/current state, MASTER_CHECKLIST,
  MASTER_ROADMAP, MODULE_REGISTRY, GUI/EXECUTION/DATA architecture docs,
  DATA_CONTROL_BACKFILL_PROGRESS, phase_list.csv, README updated with seeded bars and
  replay results. No backend restart needed (service/route already live PID 11188).

## 2026-12-29 - RSI-CROSS-ARCHIVE-CLEANUP-AND-FULL-DOC-SYNC

- **Disk cleanup:** old standalone `D:\Projects\rsi-cross` archive removed after
  native RSI Cross parity: 19,546 files deleted, **2.66 GB freed** on `D:`
  (free 10.78 GB -> 13.43 GB). Only an empty 0-byte folder shell remains locked by
  a running process handle; 3 Windows Recent shortcuts (~2 KB total) remain on `C:`
  and are optional cleanup. The platform's `engines/rsi_cross/`, `backend/routers/rsi_cross.py`,
  frontend `/rsi-cross`, `data/rsi_cross/` are authoritative and have no dependency
  on the removed folder.
- **Docs sync:** updated `PROJECT_MASTER_STATE`, `MASTER_CHECKLIST`, `MASTER_ROADMAP`,
  `MODULE_REGISTRY`, module docs (`RSI_CROSS`, `GUI_PLATFORM`, `EXECUTION_PLATFORM`),
  `DATA_ARCHITECTURE`, `ADR-025` addendum, `README`, and `CHANGELOG` to reflect the
  completed Trade Desk/Paper Book/Replay & Validation Pack, NSE MCP live-price dot,
  archive cleanup, current backend PID 11188, and pending/blocked jobs (real intraday
  futures feed, walk-forward calibration, 4-8 week paper-trading, known test caveats).
- **Progress & checklist refresh:** added explicit delivery/status snapshots at the top
  of `PROJECT_MASTER_STATE.md` and `MASTER_CHECKLIST.md`; updated
  `docs/modules/DATA_CONTROL_BACKFILL_PROGRESS.md` with 2026-12-29 backfill/Data Control
  status; refreshed stale `docs/phase_list.csv` (phases 1-34 complete, phase 35 blocked
  pending real intraday feed/calibration).

## 2026-12-29 - REPLAY-VALIDATION-PACK-AND-PAPER-COSTS-GUARDS

- **Paper trade cost model:** new `backend/services/paper_costs.py` estimates
  Indian stock-futures round-trip costs: slippage 3 bps/side, brokerage ₹20/order,
  STT 0.02% sell, exchange 0.00173%, SEBI 0.0001%, stamp 0.002% buy, GST 18% on
  brokerage+exchange+SEBI. `playbook_paper_book.py` now stores `gross_pnl`,
  `costs_inr`, `cost_breakdown`, net `realized_pnl` / net `realized_r`, and
  summary `total_costs_inr`; closed UI shows costs.
- **Paper-only risk guards + cutoff:** `MAX_TRADES_PER_DAY=5`,
  `MAX_OPEN_TRADES=5`, `MAX_OPEN_RISK_INR=25,000`, `MAX_DAILY_LOSS_INR=10,000`
  with `ENTRY_CUTOFF=13:00 IST`; new armed trades rejected beyond limits; ARMED
  trades expire `NO_ENTRY_AFTER_CUTOFF` after 13:00; daily loss breach activates
  kill switch (`KILL_SWITCH_DAILY_LOSS`) and blocks new armed trades. Paper Book
  response includes `guards`; UI shows guard strip.
- **EOD journal:** `data/execution/playbook_paper_journal.json` day snapshots via
  `POST /api/futures-playbook/paper/journal/snapshot` + `GET .../journal`; UI
  **Save EOD journal** button.
- **Intraday bar store + broker ingest:** new `engines/backtest/intraday_store.py`
  (`data/intraday/futures/<SYMBOL>/<interval>.parquet`, canonical OHLCV/OI/rel_volume
  schema, upsert, coverage, derived time-of-day relative volume) and
  `backend/services/intraday_ingest.py` (broker-MCP 1m/5m/15m/1h adapter;
  current adapters return cash-equity `equity_proxy` bars).
- **Replay/backtest lab:** new `backend/services/playbook_replay.py` runs the
  existing ORB+VWAP backtester on stored bars and maps trades to Paper Book
  lifecycle statuses (`T2_HIT`/`STOPPED`/`SQUARE_OFF`/`MANUAL_CLOSED` VWAP exit)
  with costs, R, equity metrics, persisted to `data/execution/playbook_replay_last.json`
  (never writes the live paper book). Routes: `GET/POST /api/futures-playbook/replay`,
  `POST /api/futures-playbook/replay/ingest`; Trade Desk has **REPLAY / BACKTEST LAB**
  panel (coverage, Run 5m replay, summary metrics, replay trade table).
- **Tests/verification:** backend `test_futures_playbook_paper.py` 10 +
  `test_futures_playbook.py` 4 + `test_playbook_replay.py` 5 +
  `test_intraday_futures_backtest.py` 6 = **25 passed**; frontend
  `FuturesPlaybookPage.test.tsx` **9 passed**; `tsc -b` clean; `vite build` passed.
  Live at 16:05 IST: replay status 0 bars / empty replay honest warning; broker
  MCP ingest tried VEDL 5m and returned honest `BROKER_MCP_UNAVAILABLE` (no active
  provider served intraday); Paper Book `guards` live (`kill_switch_active=false`,
  entry cutoff 13:00); backend restarted PID 11188; `results_acquisition_full` resumed.

## 2026-12-29 - PLAYBOOK-QUOTES-NSE-MCP-AND-STATUS-DOT

- **Quote source switched from Yahoo to NSE MCP:** added
  `engines/rsi_cross/nse_mcp.py::fetch_nse_mcp_stock_quotes` and new
  `backend/services/nse_stock_quotes.py` (NSE MCP `cm-market` cash snapshots,
  8s TTL + stale-while-revalidate background refresh, cold first fetch non-blocking
  for the card endpoint). `playbook_paper_book.py` now uses NSE MCP for both
  plan-card quotes and paper marks/marks fallback; Yahoo code removed.
- **Status indication only (no verbose text):** removed the
  `LIVE · Yahoo · x% from trigger · +y% vs EOD` subtitle/source line entirely.
  The **Live price** metric now shows only a glowing green dot when NSE MCP
  quote is from the live current session, or a red dot when the market is closed
  (outside 09:15–15:30 IST, weekday holiday detected via prior-session quote
  date). Accessibility `title`/`aria-label` carries "Live market quote (NSE MCP)"
  / "Market closed" without rendering text.
- **Market status fields:** `/api/futures-playbook/quotes` returns `market_open`,
  `status` (`live`/`closed`) and per-symbol `live`, `quote_date`, `quote_time`,
  `stale`. Quote endpoint stays fast via background cold refresh; EOD close
  fallback remains labelled `eod_close` only in data, not as text on cards.
- **Tests/verification:** backend `test_futures_playbook_paper.py` 7 tests
  (NSE MCP snapshot + service live/closed) + playbook 4 + nse_mcp 12 = 23 passed;
  frontend `FuturesPlaybookPage.test.tsx` 8 passed (live green dot + closed red
  dot, no verbose text); `tsc -b` clean; `vite build` passed. Live at 15:35 IST:
  NSE MCP returned ACUTAAS ₹4486.00, RELIANCE ₹1217.00, VEDL ₹222.80 with
  `quote_time 15:35:27`; after 15:30 IST marked `market_open=false`/red dot as
  expected. Backend restarted PID 12472 on `:8001`; `results_acquisition_full` resumed.

## 2026-12-29 - PLAYBOOK-LIVE-PRICE-ON-PLAN-CARDS

- **Live price on Trade Desk plan cards:** added `Live price` as the first metric
  on every LONG/SHORT plan card, alongside Trigger, Entry zone, Stop loss and
  T1/T2. It shows the live stock quote, source (`LIVE · Yahoo` or honest
  `EOD fallback`), distance from trigger (or `trigger reached`), and `% vs EOD`.
  The footer label was corrected from `LTP` to `EOD close` for the screened close.
- **Quotes endpoint:** `GET /api/futures-playbook/quotes?symbols=...` (max 20
  validated symbols) returns live prices, source, reference EOD close and
  `change_pct`; `stock_quote_snapshot` in `playbook_paper_book.py` powers it.
- **Frontend refresh:** plan quotes poll every 10s while the page is open and
  Refresh also refetches quotes; quotes are cached 5s.
- **Tests/verification:** backend `test_futures_playbook_paper.py` 6 +
  `test_futures_playbook.py` 4 = 10 passed; frontend `FuturesPlaybookPage.test.tsx`
  8 passed (added live price + EOD fallback cases); `tsc -b` clean; `vite build`
  passed. Live endpoint verified at 15:11 IST: VEDL ₹222.78 (+0.17% vs EOD),
  ACUTAAS ₹4,497.70 (+0.17%), RELIANCE ₹1,217.40 (-1.06%), all `yahoo_live`;
  backend restarted PID 29068 on `:8001`; `results_acquisition_full` resumed.

## 2026-12-29 - PLAYBOOK-PAPER-BOOK-AND-LIFECYCLE

- **Paper-trade book backend:** new `backend/services/playbook_paper_book.py`
  persists paper trades atomically in `data/execution/playbook_paper_trades.json`.
  Each plan creates an `ARMED` record with trigger, stop, T1/T2, lot size, qty,
  planned risk and plan snapshot; lifecycle `ARMED -> OPEN -> T1_HIT ->
  T2_HIT / STOPPED / SQUARE_OFF / MANUAL_CLOSED / CANCELLED / EXPIRED`.
  Evaluation is conservative (stop checked before targets), tracks MTM P&L, R,
  MFE/MAE and price source (Yahoo live quote with EOD-close fallback labelled;
  quotes can also be injected for offline testing).
- **Paper routes:** `GET /api/futures-playbook/paper` (open/closed/summary),
  `POST /api/futures-playbook/paper/trades` (arm from current playbook; rejects
  non-tradable plans), `POST /api/futures-playbook/paper/mark` (fetch/accept
  quotes and mark), `POST .../paper/trades/{id}/close` (manual close/cancel armed)
  and `POST .../paper/trades/{id}/cancel`.
- **Trade Desk UI:** added **Paper Trade** button on each tradable plan (disabled
  with reason for non-tradable), a persistent **PAPER BOOK** panel under the Build
  Playbook card with summary tiles (open/armed/active, unrealized P&L, realized
  P&L, total P&L, open planned risk, closed edge), open/armed trades table
  (trigger/entry, stop/T1/T2, qty, last price/source, MTM P&L/R, Close/Cancel),
  closed trades table and Refresh prices button. Paper book is explicitly separate
  from live broker positions in Portfolio.
- **Live verification:** created VEDL SHORT paper trade at ₹221.54 trigger, qty
  1150, planned risk ₹4,634.50; marked trigger -> OPEN; marked ₹220.00 -> MTM
  `+₹1,771` / `+0.382R`; manual close -> realized `+₹1,771` (100% win edge shown
  for 1 trade); test record removed so the user's paper book starts clean.
- **Tests:** backend `test_futures_playbook_paper.py` 5 + `test_futures_playbook.py`
  4 + `test_intraday_futures_backtest.py` 6 = 15 passed; frontend
  `FuturesPlaybookPage.test.tsx` 6 passed; `npx tsc -b` clean; `vite build` passed.
  Backend restarted 14:47 IST (PID 28212 on `:8001`); paper endpoints verified 200;
  `results_acquisition_full` restarted from checkpoints.

## 2026-12-29 - TODAYS-FUTURES-PLAYBOOK-AND-ORB-BACKTEST-FOUNDATION

- **Today's Futures Playbook (Phase 1, paper-only):** new
  `backend/services/futures_playbook.py` + `GET /api/futures-playbook` +
  `frontend/src/pages/FuturesPlaybookPage.tsx` (route `/trade-desk`, nav label
  `Trade Desk`). Uses existing EOD technicals, key levels, F&O OI intelligence,
  sector rotation, participant regime and latest NSE F&O bhavcopy contract
  `NewBrdLotQty` (224 contract IDs matched) to build bounded LONG/SHORT stock-
  futures plans: trigger/entry zone, structural/ATR stop, T1 1.5R/T2 2.5R,
  risk-budget sizing (`lots = floor(risk budget / (stop distance × lot size))`),
  entry/SL/targets, rationale, invalidation and explicit `NO TRADE` state.
  Scores are labelled **UNCALIBRATED · PAPER ONLY**, F&O staleness down-weights OI
  50%, margin is not estimated. Live verified: 224 universe / 218 eligible, 91 long
  + 159 short scored; top longs ACUTAAS/INDUSINDBK/ATHERENERG, top shorts
  VEDL/GODREJCP/HAVELLS (as_of technical 2026-12-28, F&O 2026-12-24 warning).
- **Intraday ORB+VWAP backtester foundation (Phase 2):** new
  `engines/backtest/intraday_futures_backtest.py` (`OrbVwapConfig`,
  `run_orb_vwap_backtest`): event-driven 5m opening-range breakout with VWAP filter,
  relative-volume gate, next-bar entry, conservative same-bar stop-first assumption,
  OR-midpoint stop, R-multiple target, optional VWAP exit, 15:15 square-off, slippage
  + fee bps, one trade/symbol/day, long/short, trade list, per-symbol stats, equity
  curve R, win rate, expectancy, profit factor and max drawdown. No real historical
  intraday futures bar store exists yet (data/intraday empty); engine tested on
  deterministic synthetic bars and is ready for Phase 2 data ingestion.
- **Trade Desk layout refinement:** removed the standalone context strip and bulky
  amber validation box; regime, smart money, Tech/F&O dates, universe and long/short
  scored counts now sit as compact chips inside the Build Playbook card (right-side
  empty space), with risk/trade + sizing + generated timestamp on a subtle meta row
  and a one-line compact paper-only warning line. Frontend tests 3 + build passed.
- **Verification:** backend `test_futures_playbook.py` 4 passed +
  `test_intraday_futures_backtest.py` 6 passed + live marquee 10 passed = 20 passed;
  frontend `FuturesPlaybookPage.test.tsx` 3 + `AppRouteBaseline.test.tsx` 12 = 15
  passed; `npx tsc -b` clean; `vite build` passed. Backend restarted 14:21 IST
  (PID 22296) after `/api/data/kill`; `results_acquisition_full` resumed from
  checkpoints; `/api/futures-playbook` 200 live. Docs updated.

## 2026-12-29 - LIVE-MARQUEE-1S-REFRESH

- **1s refresh enabled:** `CACHE_TTL_SECONDS=1.0`, `LIVE_REFRESH_SECONDS=1`,
  `REFRESH_WAIT_SECONDS=0.8`; frontend polls 1s while market/session open (background
  enabled) and uses `refresh_seconds` from the API. Fixed the constructor clamp
  (`max(5, refresh_seconds)` -> `max(1, ...)`) that kept `refresh_seconds` at 5 after
  the first restart; slow cold fetches now return static immediately for subsequent
  polls while the background handshake is in flight.
- **Failure backoff preserved:** normal 1s refresh; after an upstream failure the
  failure entry waits 10s before retrying upstream; stale live <=10 min then 30D.
- **Verification:** backend restarted 13:25 IST (PID 33688 on `:8001`);
  `/api/market/indices` returns `refresh_seconds: 1`, mode `live`, request latency
  0.04-0.53s warm; consecutive ~1s polls showed NIFTY 50 moving
  `25,201.95 -> 25,203.85 -> 25,202.25 -> 25,202.00`; `results_acquisition_full`
  restarted under checkpoint/resume. Backend `test_live_indices_marquee.py` 10 passed;
  frontend `IndicesTicker.test.tsx` 4 passed; `vite build` passed.
- **Broker API source note:** NSE Live remains the marquee source. Existing broker
  integrations expose holdings/positions and verified equity/futures intraday candles;
  provider `LIVE_LTP`/`LIVE_QUOTE` contracts are documented-unvalidated and lack a
  uniform 13-index symbol mapping, so broker index quotes are not wired speculatively.

## 2026-12-29 - LIVE-MARQUEE-REFRESH-TUNING-AND-CLEAN-LABELS

- **Refresh tuning:** `IndicesTicker` polls every 5s while market/session is open
  (`refresh_seconds: 5`) with `refetchIntervalInBackground: true`; backend cache TTL
  reduced 15s -> 4s. Removed per-symbol `LIVE` / `STALE` / `30D` tags — the mode is
  shown once in the header `NSE LIVE` / `NSE STALE` / `NSE 30D`; symbols show only
  name, live level and % change (30D return only outside hours).
- **Stale keep-alive snapshot fix:** NSE `allIndices` keep-alive requests now send a
  cache-busting `_=<epoch ms>` param plus `Cache-Control: no-cache` / `Pragma: no-cache`.
  Before the fix backend kept returning `as_of 13:02` while a direct NSE request showed
  `13:04` and fresh values; after the fix values changed across consecutive 5s polls
  (NIFTY 50 25,185.25 -> 25,182.90 -> 25,185.35 -> 25,185.90).
- **Backend restart:** restarted 13:05 IST (PID 10956 on `:8001`) to load cache-busting
  and fast TTL; `/api/data/runs` also recorded the cleanly stopped prior backfill run
  (`status: stopped, pct: 72, duration 25:13`) while keeping last_success; restarted
  `results_acquisition_full` under checkpoint/resume code (resumes cached windows).
- **Verification:** backend `test_live_indices_marquee.py` 10 +
  `test_data_ops_run_history.py` 3 + `test_data_ops_progress.py` 7 = 20 passed;
  frontend `IndicesTicker.test.tsx` 4 passed; `npx tsc -b` clean; `vite build` passed.

## 2026-12-29 - DATA-CONTROL-LAST-RUN-HISTORY-AND-BACKEND-RESTART

- **Last successful run history:** `GET /api/data/runs` returns persisted per-engine
  `last_run`, `last_success` and recent `history` recorded in
  `data/cache/data_ops_run_history.json` (atomic JSON writes). Terminal engine states
  (`done` / `failed` / `stopped`) are recorded before SSE completion; a failed/stopped
  attempt preserves the previous successful run. Engines with no recorded history yet
  synthesize an honest `source: "artifact"` last-success date from their output file
  mtime (quarterly_results.csv, valuation_scores.csv, extended_financials.csv,
  quarterly_shp.csv, stock_history manifest).
- **Data Control UI:** backfill rows now show `Last successful run · <date/time IST>`
  (artifact fallback includes `file artifact` in sub-line) with 100% bar,
  duration, records/coverage and a `Latest attempt failed · <date>` warning when
  applicable; never-run rows show `Never run · no data record` instead of
  `Not run in this session`. Status falls back to `LAST OK` when `/data/status` has no
  entry; loading hint notes last successful run retention.
- **Status reliability:** optimized `_file_info` (raw newline row count + local-CSV date
  column scan bypassing the PostgreSQL pandas bridge) removes ~20s of PG round-trips;
  added `extended_financials` status entry/mapping; `fetchDataStatus` timeout raised to
  60s. Cached live `/api/data/status` now responds ~0.4s; first build ~19s under load.
- **Tests:** `tests/test_data_ops_run_history.py` 3 passed + `test_data_ops_progress.py`
  7 passed (incl. SSE run persistence assertion); `DataControlPage.test.tsx` 7 passed
  (new last-success/failed-attempt/artifact tests); `npx tsc -b` clean; `vite build`
  passed.
- **Backend restart + activation (completed 2026-12-29 12:34 IST):** stopped active
  old-code backfill via `/api/data/kill`, restarted backend (PID 32360 on `:8001`);
  `/api/market/indices` now serves live NSE quotes (`mode=live`, source
  `nse_all_indices`, NIFTY 50 25,215.8 / -0.69% verified 12:34 IST); `/api/data/runs`
  returns all 8 engines with artifact dates; `/api/data/status` returns 13 acquisition +
  19 intelligence modules. Restarted `results_acquisition_full` backfill under the new
  checkpoint/resume code (PID 3920, running); it restarts from window 1 because the old
  process had no checkpoint, with XML cache reuse.

## 2026-12-29 - LIVE-INDEX-MARQUEE-DURING-MARKET-HOURS

- **Live index marquee:** `IndicesTicker.tsx` now renders live NSE index levels and
  intraday `%` change with a `LIVE` badge during market hours (Mon-Fri 09:15-15:30 IST),
  instead of static 30D returns. Outside market hours, on an exchange holiday, or when
  live quotes are unavailable it keeps the stored 30D `index_momentum` snapshot (`30D`
  badge). Stale live quotes show an amber `STALE` badge; per-item fallback is supported
  when a source lacks an index.
- **Backend service:** new `backend/services/live_indices.py` (`LiveIndicesService`)
  sources all 13 key indices from NSE public `allIndices` in one request using a
  persistent keep-alive `requests.Session`, with NSE MCP `cm_get_index_quote`
  (`fetch_nse_mcp_index_quotes` in `engines/rsi_cross/nse_mcp.py`) as fallback.
  Quotes carry `live_price`, `live_change`, `live_change_pct`, `live_prev_close`,
  `live_timestamp`, `live_source`; response adds `mode`, `market_open`, `source`,
  `as_of`, `fetched_at_ist`, `stale`, `fallback`, `refresh_seconds`, `warnings`.
- **Freshness/performance policy:** NSE's first request on a fresh TCP session takes
  ~17-20s (cold anti-bot handshake) while keep-alive refreshes take ~0.1s, so refreshes
  run in a daemon thread; the endpoint returns immediately with cached live/static data
  (first load shows 30D briefly then live on the next poll). Cache TTL was tuned from
  15s to **4s** and polling from 20s to **5s** later on 2026-12-29 (see refresh tuning
  entry above), with stale-live window up to 10 min, holiday detection via NSE
  timestamp date (negative cache 5 min), `Cache-Control: no-store`, and no upstream
  calls outside market hours.
- **API/UI wiring:** `GET /api/market/indices` (existing static fields retained for
  compatibility), `IndicesTicker` polling **5s** while market/session open (5 min
  otherwise) with `NSE LIVE`/`NSE 30D` header badge and tooltips; per-symbol tags removed
  in the refresh-tuning pass; shared IST market-hours helpers extracted to
  `frontend/src/utils/marketHours.ts` and reused by RSI Cross.
- **Verification:** `tests/test_live_indices_marquee.py` 9 passed (market-hours gate,
  static fallback without fetch, live merge/cache, MCP fallback, stale cache ->
  static expiry, slow cold-fetch non-blocking, holiday negative cache, normalizers,
  route wiring); combined RSI Cross/freshness run 41 passed with the known pre-existing
  date-fixture failure (`test_scheduled_future_dates_are_not_misclassified_as_quality_warnings`);
  frontend IndicesTicker 4 + RsiCrossWorkspace 4 passed; `npx tsc -b` clean;
  `vite build` passed. Live NSE allIndices/MCP fetch verified directly (all 13 indices).
- **Activation:** live route/service verified directly and via TestClient; backend was
  restarted later on 2026-12-29 12:34 IST (see DATA-CONTROL-LAST-RUN-HISTORY-AND-BACKEND-RESTART
  entry above), which also activated the financial-results checkpoint/resume code and
  exposed `/api/market/indices` live quotes.

## 2026-12-28 - REGIME-STRIP-DATA-REFRESH-AND-DII-RETAIL

- **Top regime data audited and refreshed:** participant F&O acquisition found the
  2026-12-28 NSE session available via nselib (the 18:00 pipeline run had captured only
  through 2026-12-24). Refreshed F&O participant history (+1 row), participant flow
  scores, participant intelligence, sector capital flow (29 sectors, +29 rows), sector
  flow scores, sector rotation (27 sectors, price as-of 2026-12-28) and bull-run
  probability.
- **Latest verified values (2026-12-28):** NEUTRAL | Smart Money +1.19 | FII Conv 50.0% |
  DII Conv 35.0% | Client/Retail conviction 75.0% | Retail score +38.62 | retail cash flow
  score -12.91 | Cash Institutional Score +1.66 | Ensemble Score -7.62.
- **API extension:** `GET /api/market/regime` now also returns `dii_conviction_pct`,
  `client_conviction_pct`, `retail_score` and `retail_cash_flow_score`; `data_date` is
  2026-12-28 with freshness state EOD after refresh.
- **UI extension:** `RegimeBanner` now shows DII Conv, Retail score (Client F&O flow score,
  contrarian) and the participant data session date alongside the existing NEUTRAL /
  Smart Money / FII Conv strip; `MarketRegime` frontend type updated.
- **Verification:** backend restarted (PID 13660); `/api/market/regime` and
  `/api/market/context` return data_date 2026-12-28 with new fields; frontend
  `npx tsc -b` clean; Auth/Route tests 21 passed; `vite build` passed. Note:
  `tests/test_market_freshness_contract.py` has one pre-existing date-fixture failure
  (`test_scheduled_future_dates_are_not_misclassified_as_quality_warnings`, mocked now
  Aug 2026 vs tmp file mtime Dec 2026) unrelated to this change.

## 2026-12-28 - BROKER-MULTI-ACCOUNT-ALL-PROVIDERS

- **Multi-account rollout completed for every broker integration:** Dhan, HDFC Sky,
  Zerodha Kite, Groww, Upstox, INDmoney, Kotak Neo and Motilal Oswal (8 MCP providers)
  plus Angel One SmartAPI, ICICI Securities Breeze and Paytm Money Open API (3 official
  REST providers). SBIcap Securities remains CSV-import only.
- **Account identity:** immutable `account_key` (`provider` for the primary/legacy
  account; `provider-<SHORTCODE>` for additional accounts) + mutable `short_code`
  (2-6 uppercase letters/numbers, unique per broker) and optional `label`. Primary
  accounts keep provider-key compatibility (`dhan`, `hdfc-sky`, etc.).
- **Broker layer:** `engines/broker/mcp_broker.py` and `engines/broker/rest_brokers.py`
  now expose account-keyed auth stores, per-account tokens/reauth, account status,
  active-account tracking, rename/update and per-account disconnect. Additional-account
  login flows accept `short_code`/`account_id`; pending retries reuse the pending attempt
  and return a fresh link; duplicate initials are blocked only against committed accounts.
- **Snapshots & sync:** broker snapshots are account-keyed
  (`broker_holdings_<account_key>.csv`, `broker_positions_<account_key>.csv`); combined
  CSVs include the account key in `broker`. `engines/broker/sync_engine.py` syncs every
  connected account and reports `provider`, `account_key` and `short_code`.
- **API surface:** `PATCH /api/broker/accounts/{account_key}` and
  `DELETE /api/broker/accounts/{account_key}` work for MCP and official API accounts;
  `GET /api/broker/status` returns account-keyed `accounts[]` plus aggregated provider
  summaries; `/api/portfolio` returns one book per connected account.
- **Frontend:** Settings broker panels generalized for all providers with initials input,
  connected-account list, Rename / Reconnect / Disconnect, and Incognito/Private-window
  guidance plus copyable login link (no auto `window.open` for additional accounts).
- **Tests:** `tests/test_dhan_multi_account.py` (4 passed incl. multi-account official API),
  `tests/test_broker_mcp.py`, `tests/test_broker_mcp_expanded.py`,
  `tests/test_rest_brokers.py`, `tests/test_broker_holdings_portfolio.py` passed;
  frontend Settings/Portfolio/Broker tests 25 passed at that step.
- **Live verification:** Dhan `PD` 184 holdings, Dhan `SKHUF` 42 holdings, HDFC Sky `MAIN`
  83 holdings / 27 MTF; `/api/portfolio` served 3 independent books after backend restart.

## 2026-12-28 - PORTFOLIO-DASHBOARD-UNIFORM-HOLDINGS-AND-BROKER-LOGOS

- **Portfolio Dashboard (first tab):** `frontend/src/pages/PortfolioPage.tsx` now opens on
  a Dashboard tab containing an independent gizmo per connected broker account in
  connection order: logo, broker + initials, current value, unrealized P&L, invested,
  holdings count, Cash/MTF split, F&O count, top holdings by weight and `Open book ->`.
- **Ledger tab retired from primary navigation:** the manual ledger/tab is no longer a
  main tab; it remains reachable from Dashboard via `Open manual ledger` as an optional
  fallback for non-API brokers/CSV imports and manual lots.
- **Uniform holdings UI:** one holdings/MTF table with `Product` (`Cash` / `MTF`);
  MTF rows matching holdings are tagged MTF not duplicated; MTF-only rows appended;
  non-MTF open positions moved to an independent `F&O POSITIONS` card. HDFC live view:
  56 Cash + 27 MTF. Holdings table headers are sortable and include `Long SL`,
  `Target 1`, `Target 2` from `key_levels.csv` (225/233 coverage).
- **Broker logos:** local assets added under `frontend/public/broker-logos/` for all 12
  supported brokers and reusable `frontend/src/components/BrokerLogo.tsx` with letter
  fallback; shown in Portfolio tabs/gizmos, Broker page tabs and Settings broker rows.
- **Portfolio backend fixes:** HDFC holdings/MTF normalization; refresh timeout reduced
  by announcement caching (~2-4 s); broker portfolio overlay sector fallback and
  combined ML-score preference; stock API adds `cmp_close_inr`.
- **Tests:** `frontend/src/test/PortfolioPage.test.tsx` updated for Dashboard-first flow,
  gizmos and manual-ledger fallback (5 passed in that file); full frontend broker UI
  suite 25 passed.

## 2026-12-28 - SETTINGS-ADMIN-RESEARCH-EMPIRICAL-UI-REDESIGN

- **Settings hub redesign:** Settings is now a sectioned workspace with overview rail and
  left navigation: INTEGRATIONS (Broker Integration, Market Data Providers, AI Provider
  Chain), PLATFORM (Platform & Session, Data & Notes), ADMINISTRATION (Admin Console link).
  `Broker Integration` is the default section with full-width broker catalog.
- **Admin Console restyle:** `/admin` rebuilt in the same dark compact template with
  header/access pills, overview cards, grouped sidebar (ACCESS / INTELLIGENCE / RELATED),
  themed Users/API Keys/Auth Config/Veda Access/My Password panels, and Research /
  Empirical Cases inside the same shell.
- **Research Control Centre:** restyled to template cards, compact KPI tiles and a
  sub-tab strip (Dashboard, Missions, Runs, Approval Queue, Contradictions, Knowledge
  Gaps, Sources, Research History, Schedules, Analytics); responsive auto-fit grids.
- **Empirical Intelligence / Case Intake:** grouped Single Case form (Case identity,
  Birth data, Event, Source, Cutoffs), themed header counters, staged bulk-import preview
  cards, dark tables, and consistent pills/buttons.
- **Native select readability:** global dark `color-scheme` and option colors added in
  `frontend/src/index.css`; fixes white-on-white option text in Windows Chrome that was
  only readable on hover. All admin/API role and Veda selects use dark option styling.
- **Tests:** added `frontend/src/test/AdminPage.test.tsx` (2 passed); research/empirical/
  settings/auth suites passed (26 passed across Research/Empirical/Admin/Settings at that
  step); `npx tsc -b` clean and `vite build` passed.

## 2026-12-28 - LOGIN-AUTH-UI-AND-STATUS-LINE-ACTION

- **Login screen redesigned:** `frontend/src/pages/LoginPage.tsx` + `LoginPage.css` now use
  the RSI Cross split-screen desk-paper layout: dark left rail with brand, dateline,
  headline, copy, flow chart graphic and metadata; warm right paper panel with sign-in
  form, show/hide password toggle, alert styling and footer notes. RSI Cross fonts copied
  to `frontend/public/fonts/` and loaded as Auth Instrument Sans / Auth IBM Plex Mono.
- **Login action in top status line:** an icon-only login link is placed in the
  `NEUTRAL / Smart Money / FII Conv` regime banner at the far right, aligned directly
  above the Veda header button (36px slot, 16px right margin, min-height 30px). Uses the
  animated 3D user avatar at `frontend/public/icons/user-3d-motion.svg` (transparent
  background, gradient wave colors, flowing wave ribbons, bob/sway motion, hover zoom-in
  via `.login-avatar-link`) at 26x26 matching the Veda orb size.
- **Local login when auth disabled:** `LoginPage` no longer auto-redirects when backend
  auth enforcement is disabled; `AuthGate` preserves a locally stored login session in
  auth-disabled mode so an existing local account (e.g. admin) can be used to switch
  roles/preview admin features. Production auth semantics are unchanged.
- **Tests:** `AuthHardening.test.tsx` + `AppRouteBaseline.test.tsx` 21 passed; broader
  frontend auth/settings run 38 passed; `npx tsc -b` clean and `vite build` passed.

## 2026-12-28 - REIT-INVIT-PRICE-HISTORY-AND-INTELLIGENCE

- **Price history fixed:** `HISTORY_SERIES = {"EQ", "RR", "IV"}` in `config.py`;
  acquisition and stock-history builder retain REIT (`RR`) and InvIT (`IV`) series.
  Backfilled 2026 raw + adjusted bhavcopy (252 sessions) and 19 trust parquet histories.
  Dhan 6 REIT holdings (EMBASSY, MINDSPACE, BIRET, NXST, KRT, BAGMANE) now show real
  LTP/value/P&L instead of cost fallback.
- **Intelligence fixed:** technical, key levels, price momentum, bull-run, ML feature
  matrix and `ml_scores_combined.csv` now include RR/IV and use classification v5;
  portfolio overlay and sync overlay use combined ML scores/classification fallback;
  stock API exposes `cmp_close_inr`. Reran technical/key_levels/price_momentum/bull_run/
  ml_scorer/trade_conviction/portfolio; all six live REIT rows populated.
- **Portfolio overlay:** key-level Long SL / Target 1 / Target 2 coverage 225/233.

## 2026-12-28 - SECTOR-ROTATION-AND-CLASSIFICATION-V5

- **Sector rotation bug fixed:** sanity CSVs under `sanity/*_sanity.csv` are excluded
  from rotation inputs; 27/27 sectors restored. Anchored relative-performance price axis
  and visible rotation/sector fixes applied. Lifecycle grouping kept intentional:
  `EARLY_ROTATION -> STRONG_ACCUMULATION -> PRICE_LED -> NEUTRAL -> DISTRIBUTION`.
- **816 `OTHER` classification resolved:** 446 stocks + 370 ETFs classified; canonical
  `data/reference/company_classification_v5.csv` (3,119 rows), ETF registry, and
  `sector_capital_flow_engine.py` v5 with ETF exclusion. Evidence:
  `docs/audits/OTHER_BUCKET_816_SCREENER_VALIDATION_2026-12-28.md`.
- **Known remaining sector limitations:** sector page still shows 20/27 NEUTRAL due to the
  +/-15 flow deadband; FII flow is a market-level turnover-weighted proxy; composite
  renormalises missing FPI and currently matches 15/27 sectors.

## 2026-12-28 - POSTGRESQL-PHASES-1-2-AND-PIPELINE-RUN

- **PostgreSQL source-of-truth Phases 1/2 completed:** governed DB layer on
  `veda-postgres` (`127.0.0.1:5433`); the project never touches the unrelated PostgreSQL
  on port `5432`. `data/NSE/bhavcopy/**` and `data/NSE/adjusted_equity/**` remain
  file-backed raw stores.
- **Pipeline run `20261227_211645`:** 56/56 stages DONE. KU/Gann/DataLoader/report v2
  and stock-page fixes in place.
- **Data/classification follow-ups still open:** full-universe/older-history backfill,
  financial-sector ROCE/OPM null policy, explicit no-news state, F2 concall backlog
  (~4k pending), audit-harness insights false positive/P/E basis note.


## 2026-12-26 - DHAN-MCP-OAUTH-CLIENT-FIX

- **Root cause of Dhan MCP connect failure:** `mcp.dhan.co/authorize` returned
  `{"error":"invalid_client"}` because the DCR `client_id` cached in
  `broker_mcp_auth.json` (registered `2026-12-25T14:52:18`) was no longer valid
  server-side. A fresh `POST https://mcp.dhan.co/register` with the same payload/redirect URI
  returns a working client and `/authorize` responds `302` →
  `https://auth.dhan.co/consent-login?consentId=...` instead of `invalid_client`.
- **Fix:** `OAUTH_PROVIDERS["dhan"]` now sets `"ephemeral_client": True`;
  `_register_oauth_client` skips the cached DCR client for ephemeral providers and always
  registers a fresh client per Connect attempt (stores `registered_at_ts` for all clients).
  Kite/Groww/Upstox/INDmoney continue to reuse their cached DCR clients.
- **Tests:** new `tests/test_broker_mcp.py::test_dhan_connect_registers_fresh_client_every_attempt`
  (two consecutive connects get two fresh client IDs; pending/encrypted store updated).
  Targeted suite now **61 passed** (incl. 14 intraday chart tests, RSI chart-mode
  compatibility and broker MCP/REST suites).
- **Live:** backend restarted on `:8001`; `POST /api/broker/mcp/dhan/connect` returned a
  fresh `client_id` whose authorize URL resolved `302` to Dhan consent-login. Old browser
  tab with the stale client ID must be closed and **Connect with Dhan MCP** clicked again.

## 2026-12-26 - INTRADAY-CHART-BROKER-MCP

- **Intraday chart source migrated:** `GET /api/charts/ohlcv` for `1m/5M/15M/1H` now uses
  connected official **broker MCP** candles first and keeps **yfinance as explicit fallback**
  when no broker is connected or every connected provider fails. Daily+ (`1D/1W/1M/3M`)
  unchanged.
  - New `engines/broker/mcp_intraday.py` provider chain:
    1. **Zerodha Kite MCP** (`market(mode=search)` → cached `instrument_token`, then
       `market(mode=historical)`): intervals `minute/5minute/15minute/60minute`; per-request
       caps 60/100/200/400 days → current windows use 1/1/1/2 calls (1m 7d, 5M 7d, 15M 60d,
       1H 730d); parses array/object candles; CA-adjusted data.
    2. **INDmoney MCP**: `lookup_ind_keys` → `get_indian_stocks_ohlc`, arguments mapped from
       live `tools/list` JSON schema (no guessed contract); exact read-only tool allowlist
       (`DYNAMIC_MARKET_READ_TOOLS["indmoney"]`); 1-year lookback cap.
    3. **HDFC Sky MCP**: `search` → scrip token, `getCandleData(MINUTE, series=EQ)` in
       31-day chunks, 8-column row parser, resample to 5M/15M/1H anchored 09:15 IST; expired
       session marks `requires_reauth` and falls through to yfinance.
  - `engines/broker/mcp_broker.py`: new guarded `call_readonly_tool(provider, connection,
    tool, args)` used by market data; all tool/mode allowlists still apply. INDmoney
    `is_allowed_read_tool` permits only `get_indian_stocks_ohlc` and `lookup_ind_keys`
    (mutating regex unchanged; other providers cannot use them).
  - `backend/routers/charts.py`: `_fetch_intraday_yfinance` preserved as fallback;
    `_resolve_intraday_bars` tries broker MCP then yfinance and returns sanitized source
    metadata: broker success `{"source":"broker_mcp","provider":"zerodha-kite",
    "provider_label":"Zerodha Kite MCP"}`; fallback
    `{"source":"yfinance","fallback_reason":"NO_BROKER_CONNECTED" |
    "BROKER_MCP_UNAVAILABLE" | <exception>}`; yfinance error propagates when both fail.
  - `frontend/src/components/platform/SharedPriceChart.tsx`: `OhlcvResponse` adds optional
    source/provider/fallback fields; footer shows the active source (`Zerodha Kite MCP` /
    `yfinance fallback`, fallback reason in title).
- **Feasibility / NSE MCP recheck (2026-12-26):** official NSE MCP exposes two servers
  (`cm-market` 18 tools, `nse-bhavcopy` 25 tools, fully paginated) — no candle/chart tool;
  `cm-market` is current-day snapshot data delayed **1–3 minutes** (refreshed ~1 min, stale
  outside 09:15–15:30 IST), `nse-bhavcopy` is daily EOD only. NSE MCP therefore cannot serve
  historical intraday charts. Dhan MCP remains gated: stored OAuth token refresh failed
  (`requires_reauth`), account Data API plan `DEACTIVE`, historical agent-tool
  action/payload schema unverified. Kotak Neo (`get_quote` only), Motilal Oswal (LTP/EOD
  only) and Upstox MCP (documented account data only) are not used; Groww MCP tool list is
  auth-gated and not wired. HDFC stored session was already expired and is now marked
  `requires_reauth` by the first live fallback probe.
- **Tests:** new `tests/test_mcp_intraday.py` (8 tests: Kite token cache/chunking/parsing,
  HDFC 31-day chunks + 09:15 resampling, INDmoney dynamic schema + guard, provider fallback
  order, no-broker/all-fail codes) and `tests/test_charts_intraday_fallback.py` (6 tests:
  broker preferred, yfinance fallback cases, both-fail propagation, endpoint metadata) →
  **14 new tests; 61 passed** together with `test_broker_mcp.py`,
  `test_broker_mcp_expanded.py`, `test_broker_security.py`, `test_rest_brokers.py`,
  `test_broker_holdings_portfolio.py` and `tests/rsi_cross/test_charts_mode.py` (3 RSI
  chart-mode compatibility tests).
  Frontend: `tsc --noEmit` clean, oxlint no errors (pre-existing fast-refresh warnings),
  Vitest **15 files / 84 tests** passed (`--maxWorkers=1 --pool=forks`; default parallel
  workers hit a worker startup timeout on this machine).
- **Live fallback check:** with no healthy broker connected (HDFC stored session expired),
  `_resolve_intraday_bars("RELIANCE","1m")` attempted HDFC → marked reauth → yfinance
  returned 2,625 bars with `source=yfinance`, `fallback_reason=BROKER_MCP_UNAVAILABLE`.
  Live broker-success candle/latency validation requires owner reconnect in Settings on a
  trading day.
- **Docs:** new `docs/modules/INTRADAY_CHART_DATA.md`; updated
  `docs/decisions/ADR-029-Market-Heatmap-And-Data-Integrity.md`,
  `docs/modules/BROKER_MCP_CONNECTIONS.md` and this changelog.
- **Open:** owner must reconnect Zerodha Kite (recommended primary), INDmoney, Dhan or HDFC
  to validate live broker candles/latency; Dhan historical MCP adapter waits on reconnect +
  schema verification; Groww MCP market tools need authenticated tools/list audit.

## 2026-12-26 - DATA-INTEGRITY-BACKFILL

- **Raw 2026 bhavcopy full schema:** `nse_equity_acquisition_engine` now maps UDiFF column
  names (`TckrSymb`, `SctySrs`, `OpnPric`…, `TtlTrfVal` rupees → `TURNOVER_LACS` lakhs,
  `ISIN`) and merges UDiFF rows with legacy `sec_bhavdata_full` /
  `bhav_copy_with_delivery` delivery fields (`AVG_PRICE`, `DELIV_QTY`, `DELIV_PER`), both in
  `fetch_from_nselib` and the archive fallback. New CLI:
  `--refresh-full-schema YEAR` (re-download all existing dates of YEAR with forced refresh;
  calls the ISIN fill pass) and `--fill-isin YEAR` (backfill missing ISIN from sibling raw
  dates plus `equity_master.csv` / `company_fundamentals_master.csv`; fixed
  `PRVSCLSGPRIC` mapping). Ran for 2026: **252/252 files refreshed, 0 failures**; 9 dates
  without an NSE UDiFF archive zip (2026-01-15, 01-26, 03-03, 03-26, 03-31, 04-03, 04-14,
  05-01, 05-28) received ISIN from sibling dates/masters (21,919 rows). All 252 files are now
  16 columns (0 ISIN nulls; only 1 row overall lacks delivery fields).
- **Adjusted equity + stock history rebuild:** `price_adjustment_engine` incremental
  rebuilt 2026 (252/252, 0 errors). `stock_history_builder` incremental processed 270
  adjusted files (2026 + late 2025), wrote 3,075 symbols, total 5,548, manifest now
  `2025-12-05` → `2026-12-24`. 2026 rows in `stock_history` now carry `prev_close`,
  `turnover`, `trades`, `isin` (0 nulls in RELIANCE/TCS/20MICRONS/sample checks).
  **Bug fix:** builder now scans only year-partitioned `adjusted_equity/<YYYY>/` folders and
  ignores `adjusted_equity/sanity/*_sanity.csv` (raw/unadjusted anomaly extracts that were
  picked up by the incremental mtime fallback and could override adjusted rows via
  `keep="last"`).
- **Heat-map coverage integrity:** `heatmap_engine` now reports `etf_excluded` as the true
  ETF count in the candidate universe (100, not `universe − loaded`); classification v5's
  601 SME/other-series/inactive symbols (not present in the EQ-only raw archive) are
  classified against the latest raw EQ symbol set and reported as
  `outside_eq_universe_count` instead of failing `history_coverage`; genuinely missing
  EQ-tradable symbols still WARN with the missing list. Snapshot rebuilt:
  **12/12 checkpoints PASS**, `history_coverage` PASS (2,788 loaded, 601 excluded),
  `bhavcopy_schema` PASS.
- **FPI legacy month-end:** `sector_fpi_engine.resolve_report_date` maps a requested date
  missing from NSDL's dropdown to the nearest published report within 3 days. `2012-12-31`
  maps to NSDL's `2012-12-30` report (31 sectors); recovery queue cleared; dataset **353
  dates**, 2012-04-15 → 2026-12-15.
- **Checkpoints:** live `engines.common.data_checkpoints` now 6/6 PASS (bulk/block parity,
  delivery coverage, delivery parity, FPI, NIFTY 50 parity, full raw bhavcopy schema).
- **Tests:** `tests/test_nse_equity_acquisition_schema.py` (+ merge/fill-ISIN tests),
  `tests/test_fpi_engine.py` (+ resolve_report_date/month-end alias tests),
  `tests/test_heatmap_engine.py` (+ true ETF exclusion/outside-EQ and missing-EQ-tradable
  WARN tests), new `tests/test_stock_history_builder_sanity.py`; targeted run **23 passed**.
- **Docs:** updated `docs/modules/MARKET_HEATMAP.md`, `docs/decisions/ADR-029-Market-Heatmap-And-Data-Integrity.md`
  (incl. explicit NIFTY 50 MCP finite look-back + older-cache merge note) and this changelog.
- **Open:** live owner broker login/sync for new MCP/API providers; broker-MCP intraday
  chart migration; pre-2026 legacy raw files still lack ISIN (not force-required; 7 compact
  2025 dates remain in adjusted history).

## 2026-12-26 - ALL-BROKER-INTEGRATIONS

- **All 12 top Indian broking firms now integrated in Settings** (8 official read-only MCPs +
  3 official read-only Open APIs + CSV-only SBIcap):
  - New official MCPs: **Groww** (`mcp.groww.in`, OAuth 2.1 PKCE via `api.groww.in`; DCR
    shared client redirects to a temporary local callback listener on `localhost:52155`;
    session ~1 day), **Upstox** (`mcp.upstox.com`, OAuth 2.1 PKCE + refresh; daily re-auth),
    **INDmoney** (`mcp.indmoney.com`, OAuth 2.1 PKCE + refresh, `portfolio:read`,
    `client_secret_post`), **Kotak Neo** (`neo.kotaksecurities.com/mcp-server/mcp`,
    5-char UCC → `get_login` link → QR scan → `validate_login`), **Motilal Oswal**
    (`mcp.motilaloswal.com/mcp/`, `initiate_login` → `check_auth_status` → `mosl_get_holdings`).
  - Groww/Upstox/INDmoney use dynamic `tools/list` discovery with a name-based read-only
    guard; Kotak/Motilal use static allowlists (`mosl_place_order`/`mosl_modify_order`/
    `mosl_cancel_order`/`mosl_position_conversion` blocked). All order/alert tools remain
    unreachable; `ORDER_EXECUTE` stays blocked.
  - New official Open API adapters (`engines/broker/rest_brokers.py`) for brokers without an
    official MCP: **Angel One SmartAPI** (API key + client code + PIN + TOTP → daily JWT;
    PIN/TOTP never stored; holdings/positions; `-EQ` suffix stripped), **ICICI Securities
    Breeze** (AppKey + SecretKey + API session → `customerdetails` exchange + SHA256 checksum
    signed `portfolioholdings`/`portfoliopositions`), **Paytm Money Open API** (API key/secret
    + request_token → daily JWT; secret/request token discarded; holdings/positions).
    Encrypted store `data/portfolio/broker_api_auth.json`; sessions expire at midnight IST.
  - **SBIcap Securities** has no public API/MCP (verified) → Settings shows `CSV IMPORT ONLY`
    with an Import CSV link to Portfolio → Ledger.
- **Backend:** `mcp_broker.py` expanded to 8 MCP providers; generic `/mcp/{provider}/verify`,
  `/mcp/{provider}/callback` (groww/upstox/indmoney), `/official-api/{provider}/connect|DELETE`;
  `/broker/mcp/status` and `/broker/status` merge MCP + API providers; `sync_engine.run()`
  syncs both stores (`connection_mode` `mcp` / `official_api` / `mcp+api`);
  provider fabric manifests added for all 8 new connectable providers.
- **Settings UI:** all 12 rows have integration badges (blue MCP / violet official API / grey
  CSV-only), live statuses, expandable OAuth, login-link (HDFC Sky, Kotak Neo with UCC input,
  Motilal Oswal) and official-API credential panels (password inputs, secrets never
  redisplayed); callback notices extended to Groww/Upstox/INDmoney.
- **Verification:** `tests/test_broker_mcp_expanded.py` 7 passed + `tests/test_rest_brokers.py`
  5 passed + existing broker/MCP/security/fabric/portfolio suites passed; frontend
  `SettingsPage.test.tsx` 16 passed, `tsc --noEmit` + oxlint clean; live metadata/DCR probes
  confirmed Upstox (201), INDmoney (201), Groww (200 shared client), Motilal Oswal MCP
  initialize/tools-list (28 tools) and Kotak Neo MCP initialize/tools-list (13 tools).
- **Docs:** `docs/modules/BROKER_INTEGRATIONS_TOP12.md`, updated
  `docs/modules/BROKER_MCP_CONNECTIONS.md` header.
- **Open:** live account login/sync per broker requires owner credentials; ICICI Breeze stock
  code → NSE symbol mapping; Groww local callback relay assumes backend and browser share the
  same host; SBIcap CSV-only until an official API/MCP exists.

## 2026-12-26 - UI-REDESIGN-AND-BACKFILL-PROGRESS

- **Settings redesign:** `frontend/src/pages/SettingsPage.tsx` is now full-width/dense with
  functional tabs (Brokers & Platform / Market Data Providers / AI Provider Chain / Platform
  Notes), KPI rail, and a pre-listed top-12 Indian broking firm catalog in alphabetical order
  (Angel One → Zerodha) with legal entities. **No clients column**; non-integrated firms are
  disabled (`NO OFFICIAL MCP` / `Not integrated` / `Unavailable`); official read-only MCPs
  (Dhan, Zerodha Kite, HDFC Sky) expand the existing `McpConnectPanel` inline and reflect live
  `/broker/status`. HDFC Securities is labelled as connected via **HDFC Sky MCP** (separate
  from its InvestRight Open API). Provider fabric, capability resolve, AI chain and notes kept.
- **Data Control redesign:** `frontend/src/pages/DataControlPage.tsx` + `DataControlPage.css`
  use the full width with compact rows/tables. Platform Health and RSI Cross Data Quality sit
  side-by-side; Daily Pipeline uses a segmented stage strip with hover tooltips and one compact
  stage table; backup status stays inline. Verbose logs open in a right side drawer (backfill
  and backup) instead of inline row expansion; running backfill rows show Log + Stop.
- **Backfill per-engine overall progress + ETA:** new `engines/common/run_progress.py` prints
  structured `@@ENGINE_PROGRESS@@` markers. `backend/routers/data_ops.py` adds
  `EngineProgressTracker` which aggregates phase/work-unit markers (window / quarter / batch /
  symbol) with tqdm refinement, emits SSE `overall_progress` events (`pct`, phase,
  done/total, elapsed, ETA, `eta_clock` IST, duration) and never regresses. Instrumented
  financial results, shareholding, extended financials, valuation and stock-history engines.
  Fixed `/api/data/run/pipeline_backup` route validation so backup runs stream SSE.
- **Heat Map redesign:** `frontend/src/pages/HeatMapPage.tsx` renders **horizontal side-by-side
  Current | Prior** maps at every width (horizontal scroll on narrow, never vertical stack)
  with identical tile layout/sizes and one shared colour scale; Δ as tile text plus optional
  `Δ pp` basis toggle; theme monospace fonts, custom dark tooltip, lighter sector/tile
  separators; checkpoints collapsed to `Pass: x/y · Warn: z/y && Warnings (n)` with
  expandable details; FAIL still blocks the affected map. Treemap now lays out in real CSS
  pixels via ResizeObserver, fixing viewBox letterboxing in the narrower side-by-side panels.
- **Verification:** new `tests/test_data_ops_progress.py` (7 passed incl. subprocess SSE);
  targeted backend suite 49 passed + 1 pre-existing date-string assertion failure in
  `test_financial_results_acquisition.py`; RSI Cross suite 58 passed; frontend Vitest 15 files
  / 76 tests passed; `tsc --noEmit` + oxlint clean on changed files; live backend restarted
  (port 8001), `/api/heatmap/overview` 200, `/api/data/run/shp_acquisition` SSE
  verified with `overall_progress` start/marker/done frames; live browser checks clean.

## 2026-12-26 - MARKET-HEATMAP-DATA-INTEGRITY

- **Evidence-first Market Heat Map (ADR-029):** new `engines/analytics/heatmap_engine.py`
  builds a three-map EOD snapshot (Stocks / Sectors / NIFTY 50) with 1D/1W/1M (20-session)
  current-vs-prior windows, calendar alignment, ETF exclusion, Others (unclassified) bucket,
  sector price / turnover-share Δ / directional-turnover (CMF Δ, labelled price-volume proxy)
  and exact stock-level contribution rows. `backend/routers/heatmap.py` exposes
  `/api/heatmap/overview|stocks|sectors|sectors/evidence|nifty50|checkpoints`; new
  `frontend/src/pages/HeatMapPage.tsx` renders treemaps + click-to-evidence drawers and
  checkpoint chips. Nav swaps Broker → Heat Map; `/broker` redirects to `/portfolio`,
  broker export CSV upload moved into Portfolio → Ledger.
- **FPI NSDL bug fixed (not stale-gated):** NSDL selection page dropdown is authoritative;
  reports live on `fpi.nsdl.co.in` with abbreviated month filenames (`FIIInvestSector_Dec152026.html`).
  Engine now discovers dropdown URLs with a session, rejects HTTP-200 WAF "Request Rejected"
  pages, retries recovery dates. Backfill: 352 dates -> 2026-12-15 (one legacy 2012-12-31
  remains in recovery); Jun-30-2026 parse matches existing totals exactly.
- **NIFTY 50 official source:** `engines/rsi_cross/nifty.py` now uses NSE MCP
  `get_index_history` (single MCP session chained ≤12-month chunks) -> nselib official API ->
  cache; yfinance fallback removed; provenance sidecar `nifty50_daily.meta.json`; partial
  MCP look-back merged over older cached history. Live verified 2026-12-24 close 25,280.40.
- **Charts:** added `1m` (minute, lowercase) alongside 5M/15M/1H/1D/1W/1M/3M; uppercase `1M`
  stays 1 Month and renders as `1Mo` in UI. Legacy yfinance intraday path remains behind
  source-gate pending broker-MCP market-data replacement (NSE MCP has no historical intraday).
- **Classification v5 + constituents:** new `engines/analytics/classification_refresh_engine.py`
  enriches v4 from NSE index constituent `Industry` fields (100/106 lists): +672 symbols,
  +562 mapped, +110 remaining OTHER; total 2,795; conservative ambiguous-industry map.
  NIFTY 50 constituents refreshed (BSE added, WIPRO removed).
- **Data checkpoints before plotting:** `engines/common/data_checkpoints.py` writes
  `data/intelligence/data_checkpoints.json` (merged into heat-map snapshot): live
  bulk/block NSE parity PASS (845/845, ₹34,214.15 cr), delivery parity PASS + coverage
  40/40 PASS, FPI latest 2026-12-15 PASS, NIFTY 50 NSE MCP parity PASS, bhavcopy schema WARN
  (compact 8-col archive), history coverage WARN (601 missing parquet files).
- **Root-cause fixes:** rotation intelligence reads adjusted bhavcopy + official NIFTY 50
  benchmark, price momentum from current 5D relative return, `combined_score` renormalised
  without fillna(0), `rotation_signal` uses current FII-flow proxy + price momentum;
  bulk/block engine gap-aware ≤30-day range chunks + backfill to 31,258 rows / 236 dates and
  RETAIL fallback renamed UNCLASSIFIED; new delivery history backfill engine (44 sessions,
  validated vs raw bhavcopy); raw bhavcopy acquisition schema preserves full UDiFF fields.
- **Verification:** targeted backend tests 40 passed + RSI Cross suite 58 passed; frontend
  `tsc --noEmit` clean, 15 files / 74 vitest tests passed; live backend restarted and
  `/api/heatmap/*` endpoints + `/api/charts/ohlcv?timeframe=1m|1M` verified 200.
- **Open:** raw 2026 bhavcopy full-schema backfill + adjusted/stock_history rebuild; broker
  MCP intraday chart migration; 1 old FPI recovery date; NIFTY 50 MCP look-back merge note.

## 2026-12-25 - MULTI-BROKER-BOOKS-POSITIONS-REDESIGN

- **Multi-broker sync (ADR-028, supersedes ADR-027's single active-sync-broker rule in part):**
  `sync_engine.run()` syncs every connected MCP broker (Dhan, HDFC Sky, Zerodha Kite)
  independently. Per-broker snapshots `broker_holdings_<provider>.csv` /
  `broker_positions_<provider>.csv`; combined `broker_holdings.csv` /
  `broker_positions.csv` rebuilt from all connected brokers after each sync. Sync returns
  `status` (`DONE`/`PARTIAL`/`FAILED`), `brokers`, `providers`, `positions_count`;
  `active_provider` is display-only.
- **MTF/pledged holdings included:** HDFC `normalize_holdings` prefers
  `net_holding_quantity` (free + pledged/MTF shares), bringing HDFC from 40 to 56 securities
  (26 pledged/MTF rows incl. ACC 28, ITC 214, EQUITASBNK 684); `_hdfc_holdings_rows` retries
  up to 3× on HDFC's intermittent `{"status":"","data":{"holdings":null}}` response.
- **Open positions (F&O / intraday / MTF) support:** `McpBrokerAdapter.get_positions()` now
  pulls Dhan `portfolio_agent_tool(action="positions")` (text parser), HDFC
  `fetchPositions(type=historical|live)` and Kite `portfolio(mode=positions, view=net)`;
  stored per broker, exposed via `GET /api/broker/positions?broker=<id|all>`, included in
  `/api/portfolio` `brokers[].open_positions`; positions errors are non-fatal
  (`positions_error`).
- **Portfolio API/engine:** `broker_portfolio(provider)` and `ledger_portfolio()` added;
  combined snapshot aggregated by symbol (summed qty, weighted avg cost) for the overall
  summary; `GET /api/portfolio` now returns `brokers` (separate per-broker books with
  analytics + positions + open_positions) and `ledger`, alongside the compat combined
  `analytics`/`positions`. `GET /api/broker/status` adds `brokers` and `positions_count`.
- **Broker & Portfolio redesign (dense terminal, design skills applied):**
  Broker page now has a 1-line broker status strip, broker tabs + compact sync toolbar on
  one row, per-book summary line, dense holdings table, F&O/MTF positions table, and CSV
  import collapsed behind a toggle. Portfolio page has a compact 5-card KPI summary rail
  across all books, one tab per connected broker + `Ledger` tab (manual transaction form,
  CSV import, transaction history moved into Ledger), separate per-book tables, and risk/
  stress/sector analytics collapsed behind «Show risk & analytics». Shared table/tab/KPI
  styles in `index.css`, helpers in `frontend/src/format.ts`.
- **Live verified (both Dhan + HDFC Sky connected):** `POST /api/broker/sync-trades` → DONE,
  multi, 240 holdings (Dhan 184 + HDFC Sky 56), 0 positions (accounts report none), 0 trades,
  ~15.9 s; per-broker endpoints 200; `/api/portfolio` → 2 broker tabs + ledger, combined
  220 unique symbols, invested ₹57.97L, value ₹54.37L, P&L -₹3.60L (-6.21%); browser
  `/broker` and `/portfolio` show tabs/books with zero app errors.
- Tests: `tests/test_broker_mcp.py` 19 passed; `tests/test_broker_holdings_portfolio.py`
  9 passed (new HDFC net-qty, retry, HDFC/Dhan/Kite positions tests); combined backend
  73 passed; frontend 4 files / 24 tests re-checked (new `BrokerPage.test.tsx`, expanded
  `PortfolioPage.test.tsx`); tsc + oxlint clean. Docs: ADR-028, ADR-027 partial-supersede
  note, BROKER_MCP_CONNECTIONS, RSI_CROSS, MODULE_REGISTRY.
- Notes: Dhan/HDFC positions endpoints returned 0 open positions live, so non-empty F&O
  position parsing is unit-tested but not live-observed (Dhan text parser best-effort).
  HDFC's 27 zero-net rows are excluded. Dhan's stored refresh token was consumed during
  live debugging, so the current Dhan access token works until expiry (~1 h from 21:18)
  and then Dhan will ask for a one-click OAuth reconnect.

## 2026-12-25 - BROKER-SYNC-LIVE-FIXES

Post-login fixes after owner connected Dhan and HDFC Sky:
- **Dhan MCP read tools are action/payload based** (`{"action":"holdings","payload":"{}"}` /
  `{"action":"list","payload":"{}"}`), not natural-language prompts. `_dhan_call` now guards
  allowed actions per tool (`DHAN_ALLOWED_ACTIONS`), `_dhan_action_call` builds read actions,
  and formatted-text holdings/tradebook responses are parsed
  (`parse_dhan_holdings_text`, `parse_dhan_trades_text`). Holdings LTP/P&L is enriched from
  the local NSE parquet cache (Dhan's holdings text omits LTP). Dhan `❌` error text
  (`isError=false`) now raises `MCP_TOOL_ERROR`; unparseable holdings/trades raise
  `MCP_UNPARSEABLE_PORTFOLIO` / `MCP_UNPARSEABLE_TRADES`; "No trades executed today." imports
  0 trades.
- **SSE UTF-8 fix**: `MCPHttpClient._read_jsonrpc` decoded `text/event-stream` chunks as
  ISO-8859-1 (requests default), mangling `₹`/emoji in Dhan tool text; now decodes bytes as
  UTF-8.
- **`/api/broker/holdings` 500 fix**: `sync_engine.overlay_intelligence` required
  `confidence_score` but the pipeline emits `confidence_score_12m`, and any overlay read
  error crashed the endpoint. Overlays are now optional/schema-tolerant and the endpoint
  returns strict JSON via `to_json`/`loads`.
- **Portfolio shows broker-synced holdings**: `portfolio_engine.rebuild()` merges
  `broker_holdings.csv` snapshot positions for symbols not in the transactions ledger
  (`broker_snapshot_positions`), using the snapshot LTP as price fallback. `/api/portfolio`
  now serialises NaN intelligence gaps as `null` (strict JSON) instead of 500ing.
- **Trade notes** carry the actual broker prefix (`hdfc-sky:` / `zerodha-kite:` / `dhan:`).
- Live verified: Dhan `sync-trades` → `DONE`, 184 holdings in ~8.9 s, 0 trades (none today),
  `/api/broker/holdings` 200 (178 priced), `/api/portfolio` 40→184 positions with totals
  (invested ₹33.31L, value ₹35.25L, P&L +₹1.94L/+5.82%); browser Broker/Portfolio tables
  render. HDFC Sky's earlier 40-holding sync matched local EOD closes; HDFC is disconnected
  in the runtime store and needs reconnect for a fresh sync.
- Tests: `tests/test_broker_mcp.py` 18 passed; `tests/test_broker_holdings_portfolio.py`
  5 passed (new); combined backend 68 passed; frontend 3 files / 19 tests re-checked (full
  suite 64 passed), tsc/oxlint clean. Docs: ADR-027, BROKER_MCP_CONNECTIONS, RSI_CROSS,
  MODULE_REGISTRY.

## 2026-12-25 - BROKER-MCP-CONNECTIONS

- Added official read-only broker MCP connections (ADR-027, partially supersedes ADR-026):
  **Dhan MCP** (`https://mcp.dhan.co/mcp`, OAuth 2.1 + PKCE + dynamic client registration +
  refresh tokens), **Zerodha Kite MCP** (`https://mcp.kite.trade/mcp`, official hosted Kite
  MCP v0.4.0: OAuth 2.1 + PKCE + dynamic client registration, scope `default`, resource
  binding, bearer JWT; no OAuth refresh grant so expiry marks reauth; callback validates
  `session(mode=status)` authenticated) and **HDFC Sky MCP** (`https://api.hdfcsky.com/mcp`,
  no transport auth; `Login` tool returns HDFC Sky Open API login URL bound to the same MCP
  session; browser login + 2FA; verify via read-only `fetchHoldings`).
- New `engines/broker/mcp_broker.py`: encrypted auth store (`data/portfolio/broker_mcp_auth.json`,
  Fernet), generic Streamable-HTTP MCP client (JSON/SSE), shared OAuth 2.1 DCR+PKCE flow for
  Dhan/Kite, tool allowlists (Dhan blocks `trading_agent_tool`/`alerts_agent_tool`; HDFC blocks
  `createPriceAlert`, `Login` connect-internal only; Zerodha Kite guards tool AND mode —
  `alerts`/`open_kite_view` blocked, `orders` allows list/history/trades/all_trades only
  (place/modify/cancel blocked), `gtt` list only, `session` status only), Kite paginated
  holdings via `portfolio` and trades via `orders(list)`, holdings/trades normalizers,
  `McpBrokerAdapter`. No orders.
- `backend/routers/broker.py`: `/api/broker/mcp/status`, `POST /api/broker/mcp/{provider}/connect`
  (`dhan` / `zerodha-kite` / `hdfc-sky`), `POST /api/broker/mcp/hdfc-sky/verify`,
  `DELETE /api/broker/mcp/{provider}`, `GET /api/broker/mcp/dhan/callback` and
  `GET /api/broker/mcp/zerodha-kite/callback` (public + PKCE/state protected).
- `sync_engine` + fabric: `/api/broker/status` adds `connection_mode`/`mcp_active_provider`/
  `mcp_connections`; sync prefers active MCP then legacy REST; MCP connections upsert into
  provider fabric (`mcp-dhan` / `mcp-hdfc-sky` / `mcp-zerodha-kite`); `hdfc-sky` manifest now
  `PROVIDER_REVIEWED` with 6 capabilities (HOLDINGS, POSITIONS, FUNDS, ORDER_HISTORY, LIVE_LTP,
  INTRADAY_HISTORY); `zerodha-kite` manifest now `Kite Connect API / Kite MCP` with
  `MCP_OAUTH_PKCE`.
- Config: `VEDA_PUBLIC_BASE_URL` (default `http://127.0.0.1:8001`) and
  `VEDA_FRONTEND_URL` (default `http://localhost:5173`) for OAuth redirect/return.
- UI: Settings (Dhan MCP OAuth connect + callback banner; Zerodha Kite MCP OAuth connect +
  callback banner; HDFC Sky MCP login/2FA + Verify login; auto-poll, reconnect/disconnect;
  legacy Dhan token form removed), BrokerPage + Portfolio sync strip updated for
  Dhan/Zerodha Kite/HDFC Sky MCP; no manifest-only cards remain for these brokers.
- Docs: `docs/decisions/ADR-027-Broker-MCP-Connections.md`,
  `docs/modules/BROKER_MCP_CONNECTIONS.md`, ADR-026 superseded-in-part note, RSI_CROSS,
  MODULE_REGISTRY.
- Verified: `tests/test_broker_mcp.py` 13 passed; combined backend 58 passed; frontend
  13 files / 64 tests passed; tsc + oxlint clean. Live: HDFC connect returned real login URL
  (api_key/token_id) and pending-session verify returned pending; Dhan connect returned real
  `mcp.dhan.co/authorize` URL (PKCE S256/state/redirect); Zerodha Kite connect returned real
  `mcp.kite.trade/authorize` URL from dynamic client registration (PKCE S256/state/resource/
  scope); Dhan and Kite deny callbacks redirected correctly; `/settings` browser showed all
  three MCP connect buttons with zero console errors.
- Pending operator action: complete Dhan OAuth / Zerodha Kite OAuth / HDFC Sky login + 2FA in
  browser for live connection and post-login sync validation.

## 2026-12-25 - RSI-CROSS-PHASE3-SLICE2

- Broker MCP/REST evaluation closed with ADR-026: direct REST/WebSocket
  adapters via provider fabric, **no broker MCP** this cycle; **Dhan-first**
  (only implemented adapter) strictly entitlement-gated — live state still
  `authenticated: true`, `data_plan: DEACTIVE`, `ENTITLEMENT_BLOCKED`, all
  live/portfolio capabilities resolve to none; **Zerodha Kite** fallback
  candidate only after Dhan validation; **HDFC Sky** rejected for now
  (`POLICY_REVIEW_REQUIRED`, zero capabilities); CSV import + local-governed EOD
  + NSE MCP remain interim/research paths; `ORDER_EXECUTE` unresolvable.
  Credential-path split (keyring `DhanAuthManager` vs `broker_auth.json`)
  recorded as prerequisite before promoting portfolio sync.
- Production auth enablement: new read-only preflight CLI
  `py -3.11 -m backend.auth.preflight` (secret-free JSON, exit 0/1, no DB
  creation); `token_expiry_days` validated 1–90; production startup validation
  checks expiry before users/bootstrap; `PUT /api/auth/config` rejects disable
  in production + invalid expiry; WebSocket `/ws/live` requires
  `?token=`/`?api_key=`/Bearer/X-API-Key when auth enabled (close 1008), `/ws/`
  removed from HTTP public list; CORS allowlist via `VEDA_CORS_ORIGINS`.
- Docs: `docs/decisions/ADR-026-Broker-MCP-REST-Evaluation.md`,
  `docs/modules/PRODUCTION_AUTH_ENABLEMENT.md` (env table, preflight, bootstrap
  flow, HTTPS start, post-enable smoke matrix, rollback/incident handling),
  `docs/modules/RSI_CROSS.md`, `docs/modules/AUTH_HARDENING.md`.
- Verification: `tests/test_production_auth_enablement.py` 9 passed;
  `tests/test_auth_governance.py` 12 passed; preflight local `ready: true`
  exit 0 (existing_users 2, DB/config untouched), production+auth-disabled
  `ready: false` exit 1; RSI/Phase3/Veda regression suites re-run green.
- Remaining operator actions: activate Dhan Data API plan + rerun RX1
  validation; unify Dhan credential lifecycle; set production deployment
  env/HTTPS and run the enablement runbook.

## 2026-12-25 - RSI-CROSS-PHASE3-SLICE1

- Veda TTS prefetch lazy-gating: removed module-import `/voice/tts` prefetch
  (two pre-login 401s with auth enabled); prefetch arms only after
  `refreshCapabilities()` succeeds, skipped when `voice_enabled === false`;
  language switch prefetches only after bootstrap (`vedaStore.ts`, tests 11).
- DataControl: `/api/pipeline/status` merges the current 44-stage registry
  (`STAGES` + `STAGE_SECTIONS`, with `label/section/order`) with the saved run
  snapshot so `1G_rsi_cross` and all intelligence/risk stages always appear;
  page renders dynamic sections, dropped the hardcoded 29-stage subset and
  proxy status mappings, removed mount-time `POST /api/data/kill`, neutral
  backup-target fallback, added RSI Cross Data Quality card.
- Settings revamp: new `GET /api/chat/providers` (safe provider chain summary,
  no secrets); `SettingsPage` now shows live health/auth/pipeline state, actual
  AI provider chain (OpenCodeGo primary, Nvidia fallback, …), provider fabric
  table with connection/entitlement states + capability resolver, truthful
  manifest-only broker cards, Dhan encrypted auth form, Veda capability-policy
  badges; removed stale Groq/Anthropic/100k-tokens/localhost/10-alert-types
  hardcoding.
- Portfolio: broker sync strip using `/api/broker/status` + **Sync Holdings +
  Trades** (`POST /api/broker/sync-trades`, timeout 0) with portfolio/transaction
  invalidation; disconnected state links to `/settings` and `/broker`.
- Verification: backend `tests/test_phase3_platform_revamp.py` 5 passed,
  `tests/test_auth_governance.py` 12 + Veda provider/chat 25 + RSI Cross 51
  passed; frontend 13 files / 59 tests passed, tsc clean, targeted oxlint 0;
  live 8001 `/api/pipeline/status` 44 stages (`1G_rsi_cross` PENDING) and
  `/api/chat/providers` 10/10 configured primary OpenCodeGo; `/settings`,
  `/data`, `/portfolio` live browser checks zero console errors.
- Docs: `docs/modules/RSI_CROSS.md`, `docs/modules/AUTH_HARDENING.md`.
- Remaining Phase 3: broker MCP/REST evaluation decision; production auth
  enablement runbook/config.

## 2026-12-25 - AUTH-LIVE-SMOKE-VERIFIED

- Ran live auth-enabled smoke against backend 8001 + frontend 5173 using
  temporary admin/trader users and temporary `enabled:true`, then restored
  `data/auth/auth_config.json` (`enabled:false`) and removed temp users/sessions
  (`user_count 2 -> 2`).
- **19/19 checks passed**: anon `/api/auth/me` -> enabled true/user null; anon
  protected API 401; unauth `/rsi-cross/screener` -> `/login`; UI login returns
  to intended route and loads data; Admin page + `/api/auth/users` 200; Sign out
  clears local session and old token returns 401; post-logout protected route
  redirects; login returns to `/portfolio`; server-side session deletion while
  page open -> next SPA API 401 clears session + redirects `/login`; trader
  login 200, RSI status 200, admin users 403, logout 200 + token revoked 401.
- Expected 401s only: pre-login Veda TTS prefetch (2 unauth requests) and the
  deliberate revoked-session research call; no page errors. Noted cosmetic
  follow-up to lazy-gate Veda TTS prefetch until auth is ready.
- Docs updated: `docs/modules/AUTH_HARDENING.md`, Module 20 registry.

## 2026-12-25 - AUTH-HARDENING-FRONTEND-AXIOS

- Converted all 67 raw `fetch()` calls across 12 frontend page/store files to
  the shared axios `api` client (`frontend/src/api/client.ts`), preserving
  detail errors via `getApiErrorDetail`, adding longer/no timeouts for slow
  operations (backtests, broker sync, risk refresh/simulate, TCA, research
  refresh, CSV imports, SSE), and removing the global `window.fetch` wrapper
  from `main.tsx`. `chatApi` now shares the auth/401 interceptor.
- Added auth session helpers (`storeAuthSession`, `clearAuthSession`,
  `fetchAuthMe`, `loginRequest`, `logoutRequest`, `getApiErrorDetail`), a 401
  response interceptor (clears token/user + emits `cfip:auth-expired`, skipping
  `/auth/login|setup|me`), and React Query no-retry on 401/403.
- Added `AuthGate` (`frontend/src/components/auth/AuthGate.tsx`): bootstraps
  via `/api/auth/me`, passes through when auth disabled, redirects to public
  `/login` with `from` state when enabled/unauthenticated, and fails closed
  with Retry on network/5xx errors. `/login` moved outside AppShell and redirects
  when auth is disabled or already signed in. AppShell listens for auth events;
  logout now sends Bearer token via axios so backend revokes the session.
- Backend auth middleware `_PUBLIC` adds `/api/auth/me` and `/api/auth/logout`
  (bootstrap returns 200 `{enabled:true,user:null}` without token when auth is
  enabled; logout revokes supplied Bearer token). Added `/api/health` alias in
  `backend/main.py` for the Vite-proxied Settings health card.
- Auth-enabled-safe downloads/streams: Portfolio CSV template downloads via
  axios blob instead of anchor href; DataControl backfill/backup SSE streams
  use authenticated axios `streamSse` instead of EventSource (which cannot send
  Authorization headers).
- Tests/verification: `tests/test_auth_governance.py` 12 passed (public
  `/api/auth/me` + logout revocation + disabled-mode checks); frontend tsc clean,
  10 files / 47 tests passed (new AuthHardening tests: AuthGate, 401 clear +
  redirect, failed-login isolation, logout Bearer header, SSE parser, login
  flow/error); 0 raw `fetch(` and 0 `EventSource` in production src; live browser
  check (auth disabled) across 13 routes with no auth/session errors or failed
  `/api` calls; `/login` redirects to `/`. Local auth config remains disabled.
- Docs: added `docs/modules/AUTH_HARDENING.md`; Module 20 registry and RSI Cross
  Phase 3 checklist updated (auth hardening done; DataControl/Settings/Portfolio
  functional revamp + broker spike remain).

## 2026-12-25 - LEGACY-CORPORATE-ACTIONS-PARSER-BACKFILL

- Expanded `parse_adjustment_factor` in
  `engines/acquisition/nse_corporate_actions_acquisition_engine.py` to parse
  pre-2016 NSE split wording (`Fv Split Rs.10/- To Rs.2/`,
  `Face Value Split From Rs.10/- To Re.1/-`, `Fv Split Rs.10 To Rs.5`,
  `Agm/Fv Split Rs10 To Rs2`, `Fv Split-Rs10/-To Rs.2/-`,
  `Face Value Split From 10/- To Face Value 2/-`, `Split-Rs.10tors.2/...`,
  optional PER/PER SHARE/EACH, missing spaces/dots) while keeping current
  wording. Non-equity/unit schemes (NCRPS/preference/debentures, US-64 units,
  DVR bonus) remain unadjusted.
- Regenerated `nse_corporate_actions_derived`: 243 NA -> SPLIT, 18 BONUS ->
  BONUS_SPLIT, 4 DIVIDEND -> SPLIT (EMAMILTD, KCP, TATASTLBSL, UNICHEMLAB),
  0 regressions; adjustable actions 1,161 -> 1,408 (SPLIT 690, BONUS 687,
  BONUS_SPLIT 31; non-equity adjustable 0). All 209 legacy events checkable in
  raw bhavcopy matched expected ex-date/previous-day price ratios (0 >40%
  deviation); 52 are renamed/delisted old tickers.
- Rebuilt `price_adjustment_engine --full` (7,953 files, 0 errors),
  `stock_history_builder --full` (5,548 symbols, 2026-12-24) and RSI Cross
  incremental (counts and 12 suspects unchanged; legacy ex-dates <= 2015-03-23
  are outside the 5-year window). Verified smooth DPSCLTD 2011-12-14 11.4067 ->
  12-15 12.5000 (+9.58%, previously -89%), TITAN +6.65%, ONGC -5.55%,
  SBIN +2.08%, KCP/EMAMILTD/UNICHEMLAB/M&M/HINDZINC/DEEPAKNTR/CORPBANK.
- Parser tests extended to 66 in `tests/test_corporate_actions_refresh.py`
  (+39 legacy split and bonus+split cases).

## 2026-12-25 - CORPORATE-ACTIONS-DATA-QUALITY-REFRESH

- Fixed silent corporate-actions staleness: added shared
  `engines/common/nselib_compat.py` (`disable_brotli()`, Nifty helper delegates
  to it) for NSE `content-encoding: br` decode failures; `fetch_year` now
  raises `CorporateActionsFetchError` on failure/empty and `main()` exits 1 so
  `1C_corp_actions` fails loudly instead of reporting DONE on stale data.
  Current-year snapshots are written atomically with `replace=True` to drop
  revised/removed NSE rows.
- Fixed adjustment parser false positives: `Bonus Ncrps`, `Bonus Preference
  Shares` and `Bonus Debentures` are no longer classified as equity `BONUS`;
  `BONUS_SPLIT` rows now set `price_impact` / `volume_adjustment`. Removes
  false adjustments previously applied to TVSMOTOR (false +403% jump on
  2025-08-25), ZEEL, NTPC, DRREDDY, COROMANDEL, RADIOCITY and TVSHLTD, and
  excludes new SIYSIL/TVSHLTD NCRPS actions.
- Refreshed platform CA data (NSE live): 2026 raw 1,085 -> 2,099 rows;
  master/derived 42,317 -> 43,331; max ex-date 2026-12-30; adjustable actions
  1,139 -> 1,161 including BOSCHLTD bonus 3:1 + FV split 10->2 and TECHM bonus
  1:1. Rebuilt `price_adjustment_engine --full` (7,953 files, 0 errors),
  `stock_history_builder --full` (5,548 symbols, latest 2026-12-24) and the
  RSI Cross DuckDB incrementally (63.9s; counts unchanged).
- Verified BOSCHLTD (2026-12-22 2,736.75 -> 12-23 3,270.00, +19.5%), TECHM
  (2026-11-27 906.95 -> 11-30 950.50, +4.8%) and TVSMOTOR (2025-08-22 3,294.60
  -> 08-25 3,284.70, -0.3%); RSI consecutive-day >+30% jumps 0, suspect drops
  14 -> 12 (BOSCHLTD/TECHM cleared; remaining demergers/no-feed events flagged).
  Live `/api/rsi-cross/status` auto-reloads and reports 12 suspects.
- Added 23 regression tests in `tests/test_corporate_actions_refresh.py`; docs
  updated with remaining suspects and legacy follow-up (244 unparsed pre-2016
  split formats + 18 2010-2014 bonus+split rows, outside the 5-year RSI window).

## 2026-12-25 - RSI-CROSS-INTEGRATION-PHASE-2

- Extracted the StocksPage in-page lightweight-charts chart into shared
  `frontend/src/components/platform/SharedPriceChart.tsx` and reused it in RSI
  Cross (no KLineChart Pro / `/fullchart` in the RSI workspace). Added optional
  RSI(14) + SMA(14-of-RSI) lower pane and recent cross arrows in RSI mode;
  StocksPage kept its 7-timeframe toolbar, Reset, Snapshot, markers and footer.
- Extended `GET /api/charts/ohlcv?mode=rsi_futures` to serve continuous futures
  bars (1D/1W/1M/3M) from the RSI Cross DuckDB with RSI/SMA/cross fields for
  the shared chart; default cash path unchanged.
- Added native dark React workspace inside AppShell:
  `/rsi-cross` Market Desk dashboard (context strip, 5-cell ribbon, signal tabs,
  breadth, market-hours-gated live cash pulse, saved screens, lookup),
  `/rsi-cross/screener` (Live cash / Futures EOD, filters, sort, pagination,
  Cash LTP, volume arrows, OI/ΔOI%, CSV export, saved screens, suspect badges)
  and `/rsi-cross/symbol/:slug` (metrics, shared chart + RSI pane, recent
  crosses/bars); added **RSI Cross** to AppShell nav.
- Added per-user saved screens (`engines/rsi_cross/saved_screens.py`, SQLite at
  `data/rsi_cross/saved_screens.sqlite3`) with GET/POST/DELETE
  `/api/rsi-cross/screens` and owner isolation.
- Added suspect-drop warning banner + row/symbol badges (no auto-adjustment;
  platform corporate-actions refresh remains a follow-up).
- Verification: backend `tests/rsi_cross` 51 passed; frontend tsc clean and
  9 files / 36 Vitest tests passed; Playwright E2E flow verified dashboard,
  screener, saved screens, CSV download, symbol chart/RSI pane, StocksPage
  chart regression and zero horizontal overflow at 1514x723 / 1366x768.

## 2026-12-25 - RSI-CROSS-INTEGRATION-PHASE-1

- Added native `engines/rsi_cross/` package: copied/adapted RSI(14) + SMA(14)
  indicators/charts, legacy + UDiFF F&O bhavcopy continuous-futures builder
  (nearest expiry > 3 days, ratio roll back-adjustment, split/bonus adjustment),
  platform cash-history/classification loaders, Nifty 50 cache + SMA(200)
  regime (`nselib` with Brotli workaround, `yfinance` fallback), NSE MCP
  read-only live client, DuckDB store (`rsi-cross-1.0`) with reconciliation
  validation + atomic writes, full/incremental builder CLI and service layer.
- Added `backend/routers/rsi_cross.py` (`/api/rsi-cross/*`, `require_auth`)
  and registered it in `backend/main.py`: status, dashboard, futures/live-cash
  screener, CSV export, symbol detail, cash rows/pulse, live quotes/snapshot,
  lookup. Verified against real backend on 127.0.0.1:8001.
- Wired refresh stage `1G_rsi_cross` after `1F_stock_history` in
  `engines/orchestration/daily_refresh.py`; DataControl stage label and
  `/api/data/status` (`rsi_cross`) now report the derived DuckDB.
- Real 5-year build (2026-12-24 data): 1,256 F&O files -> 721,505 contracts ->
  249,615 continuous bars (307 symbols), 218 active F&O stock futures, 436
  snapshots, 107,687 cash bars, 1,262 Nifty days; Nifty Above SMA200; 11 daily
  cross-ups / 13 cross-downs; 61 MB DuckDB under gitignored `data/rsi_cross/`.
- Added suspicious corporate-action gap detection (`suspect_drops`, warning in
  status) because platform derived corporate actions end 2026-08-31 and miss
  recent actions (BOSCHLTD/TECHM/VEDL/POLICYBZR etc.); raw data untouched.
- Added 47 tests under `tests/rsi_cross/`; frontend tsc clean + 29 Vitest tests
  pass. Installed `duckdb` 2.0.1 locally (already listed in requirements.txt).

## 2026-12-24 - RSI-CROSS-INTEGRATION-PHASE-0

- Narrowed auth roles to `admin` + `trader` (`VALID_ROLES` in
  `backend/auth/store.py`); removed `analyst` read-only branch; `init_db()`
  maps legacy `analyst` users to `trader`; middleware rejects unsupported
  roles. Admin UI role selectors and AppShell badges updated; auth tests
  extended (create/update validation, migration, trader write access).
- Added `mcp>=1.27.2,<2.0.0` to `requirements.txt` for the NSE MCP research
  provider (no live provider code wired yet).
- Added RSI Cross config constants and derived-data namespace
  `data/rsi_cross/` (gitignored): `RSI_CROSS_DIR`, `RSI_CROSS_CACHE_DIR`,
  `RSI_CROSS_DB` (DuckDB), `RSI_CROSS_SAVED_SCREENS_DB`,
  `RSI_CROSS_NIFTY_HISTORY`, `RSI_CROSS_NSE_MCP_CACHE_DIR`.
- Recorded integration decisions in ADR-025, added `docs/modules/RSI_CROSS.md`
  and Module 20 in `MODULE_REGISTRY.md`. Auth remains disabled by default;
  production auth enablement stays blocked on Phase 3 hardening.

## 2026-08-22 - VEDA-MARKET-DATA-PROVIDER-FABRIC-001

- Added broker-agnostic provider manifests, sanitized connection metadata and
  capability-specific fail-closed resolution. Existing Dhan/CSV adapters
  remain compatible; live access, licensing and execution remain gated.

## 2026-08-22 - VEDA-MARKET-INTRADAY-DATA-FOUNDATION-001 (blocked by access validation)

- Added the bounded `intraday-market-data-1.0` foundation: exact provider
  identity, Asia/Kolkata/session semantics, timestamp separation, candle
  normalization, quality checks, deterministic aggregation and partitioned
  Parquet persistence.
- Added the lazy official DhanHQ provider seam and read-only Intraday status,
  candle, quote and option routes. Current runtime reports
  `CREDENTIALS_UNAVAILABLE`; no silent yfinance fallback is allowed.
- Preserved the legacy yfinance chart path, `/ws/live` intelligence heartbeat,
  broker/account adapter, execution adapter and EOD Swing/Positional semantics.
- VEDA now exposes only `market.intraday.data` routing/provider access. No
  strategy, BUY/SELL, prediction, ML, RAG, EMP, order or execution behavior
  changed.
- A bounded provider-access validation RX is required before Intraday
  Intelligence can begin.

## 2026-08-21 - VEDA-MARKET-POSITIONAL-AND-SWING-INTELLIGENCE-001 (operational with conditions)

- Added the read-only EOD `trade-setup-intelligence-1.0` contract for SWING and
  POSITIONAL horizons and bounded symbol screening.
- Reused existing governed Market evidence without importing legacy conviction,
  ML or recommender outputs; no BUY/SELL, target, order, intraday or prediction
  semantics were added.
- VEDA now exposes `market.trade-setup.intelligence` as a provider-owned,
  read-only capability. FII-DII remains the Market data/calculation owner.
- Focused FII/veda validation passed; full regression and release evidence are
  recorded in `docs/current-state/veda-market-positional-and-swing-intelligence-001/`.
- Next authorized activity: `VEDA-MARKET-INTRADAY-DATA-FOUNDATION-001`; not started.

## 2026-08-21 - VEDA-MARKET-FNO-INTELLIGENCE-HARDENING-001 (implemented / frozen with conditions)

Hardened the existing NSE F&O intelligence stage with explicit current and
legacy schema mapping, stock/index and future/option separation, nearest and
most-active contract policies, expiry/roll semantics, same-contract OI
windows, scoped stock/index PCR, basis alignment and source-conditioned EOD
status. Added bounded read-only F&O routes and a VEDA pass-through capability.
Focused and full F&O, stock, cross-layer, portfolio and VEDA provider checks
pass. Four canonical F&O routes are recorded in the API baseline. No raw F&O
download, participant-option attribution, trading, intraday, ML, PRED, EMP,
RAG, Jyotish or BEBOS change occurred.

## 2026-08-21 - VEDA-MARKET-PORTFOLIO-INTELLIGENCE-REBASELINE-001

Added the governed read-only Portfolio intelligence projection and API
contract at `/api/portfolio/governed`, reusing the existing Portfolio engine.
Registered the authenticated VEDA capability `market.portfolio.intelligence`
with `portfolio` entitlement and READ-only actions. Theme-history, intraday,
F&O freshness, local persistence and risk limitations remain explicit; no
trading, broker mutation, ML, prediction, RAG, EMP, Jyotish or BEBOS behavior
changed.

## 2026-08-21 - VEDA-MARKET-CORPORATE-INTELLIGENCE-FRESHNESS-AND-LIFECYCLE-RX1-001

Repaired provider-local Corporate event-calendar freshness acquisition using
the existing NSE client and official endpoint after confirming the prior nselib
Brotli decoding failure. Source failures now preserve the last valid dataset,
write explicit refresh state and return a truthful module failure status. New
event-calendar rows carry retrieval timestamps; legacy rows remain null.
Corporate responses add bounded retrieval metadata and explicit lifecycle
lineage/state fields, while quarterly result freshness discloses valid
period-end fallback and filing-date coverage. Existing contract, scheduler,
source ownership, RAG, prediction, ML, EMP, Jyotish and BEBOS boundaries
remain unchanged. Evidence is in
`docs/current-state/veda-market-corporate-intelligence-freshness-and-lifecycle-rx1-001/`.

## 2026-08-21 - VEDA-MARKET-CORPORATE-INTELLIGENCE-HARDENING-001

Hardened the existing Corporate Intelligence surface with the deterministic
`corporate-intelligence-1.0` contract. Structured NSE disclosure, event
calendar, corporate-action and financial-results lineage is explicit; lifecycle
dates and freshness remain separate; scheduled events are not treated as
completed; unknown categories and identity uncertainty remain visible. Stock
and cross-layer consumers receive Corporate only as bounded context. No RAG,
prediction, ML, EMP, Jyotish, BEBOS, identity architecture or raw provider
data changed. Evidence is in
`docs/current-state/veda-market-corporate-intelligence-hardening-001/`.

## 2026-08-21 - VEDA-MARKET-CROSS-LAYER-PERFORMANCE-RX1-001

Reduced duplicated request-scoped work in the provider-owned cross-layer
intelligence path. Institutional participant snapshots and quality inputs are
now reused within a request, and rolling-window computation is bounded to the
largest requested window. The response contract remains semantically
equivalent to the pre-change implementation. Controlled warm direct FII
cross-layer latency improved from p50 1581.37 ms / p90 1830.65 ms to p50
443.61 ms / p90 546.99 ms. No process cache, RAG, prediction, ML, EMP,
Jyotish, BEBOS, identity, source-ownership or Corporate Intelligence change
was made. Evidence:
`docs/current-state/veda-market-cross-layer-performance-rx1-001/`.

## 2026-08-21 - VEDA-MARKET-FUNDAMENTALS-ACQUISITION-RX1-001

Repaired the provider-local quarterly financial-results acquisition path:
dynamic recent filing windows replace the stale routine window list, official
NSE transport uses bounded identity encoding, missing issuers are no longer
suppressed by a populated window label, filing dates retain the full year,
statement/restatement variants are retained, and unchanged normalized output
is not rewritten. A controlled run increased the store from 32395 to 32403
records without adding a newer reporting period; the official source did not
expose a representative 2026-06-30 filing in the audited window. No RAG, ML,
prediction, EMP, Jyotish, BEBOS, Corporate Intelligence or scheduler redesign
occurred. Evidence: `docs/current-state/veda-market-fundamentals-acquisition-rx1-001/`.

## 2026-08-21 - VEDA-MARKET-FUNDAMENTALS-PROVENANCE-HARDENING-001

Added the provider-local `fundamental-evidence-1.0` projection to the existing
stock-intelligence and cross-layer contracts. Field-level source authority,
direct/derived status, reporting frequency, period-end/filing/retrieval date
semantics, frequency-aware freshness, complete-period TTM rules,
financial-sector limitations and legacy valuation safety are now explicit.
The existing `roe_pct` semantic defect is isolated as untrusted legacy output;
PE/PB remain ratios and valuation labels are not fair-value conclusions. No raw
data rebuild, RAG, ML, prediction, EMP, Jyotish, identity or institutional-flow
source decision changed.

## 2026-08-21 - VEDA-MARKET-DIRECT-INSTITUTIONAL-STOCK-EVIDENCE-002

Completed the direct-source and identity/provenance hardening activity. The
provider-owned `stock-institutional-evidence-1.1` contract now preserves
security identity resolution, deterministic source record IDs, participant raw
names and classification lineage, cadence-aware freshness, date semantics,
deduplication and evidence coverage metrics. Official NSE and SEBI source
families were assessed without scraping or adding raw provider data. The
direct daily stock-level and sector-level FII/DII gates remain explicitly
ungoverned because the available official sources do not provide a complete,
current, all-participant stock-flow tape. No prediction, ML, PRED-M4, EMP,
RAG semantic, Jyotish, subscription or BEBOS state changed.

## 2026-08-21 - VEDA-MARKET-DIRECT-INSTITUTIONAL-STOCK-EVIDENCE-001

Added the provider-owned `stock-institutional-evidence-1.0` contract over the
existing NSE-disclosed bulk/block deal tape and quarterly ownership datasets.
The stock and cross-layer contracts now preserve source dates, ownership
periods, participant-classification lineage, identity status and explicit
limitations. The direct daily stock-level FII/DII gate remains
`NO_GOVERNED_DIRECT_DAILY_STOCK_FLOW_SOURCE`; direct sector attribution remains
unsupported. No prediction, ML, LLM, RAG, EMP, Jyotish, identity or subscription
state changed.

## 2026-08-21 - VEDA-MARKET-CROSS-LAYER-INTELLIGENCE-001

Established the bounded `cross-layer-1.0` Market composition over the existing
Market, institutional-flow-1.1, sector-rotation-1.1 and stock-intelligence-1.1
contracts. Alignment, conflicts, dates, freshness, evidence quality and
institutional scope remain explicit. VEDA now exposes the formal read-only
capability and bounded natural routing. No prediction, ML, EMP, RAG, Jyotish,
portfolio or Market-data ownership change occurred.

## 2026-08-21 - VEDA-MARKET-STOCK-INTELLIGENCE-HARDENING-001

Completed the governed stock-intelligence hardening activity with operational
conditions. The existing
stock endpoint is extended additively with the bounded `stock-intelligence-1.1`
contract; no ML, prediction, PRED-M4, EMP-001, RAG semantic, Approved Core,
astrology or BEBOS state changed. Evidence is recorded in
`docs/current-state/veda-market-stock-intelligence-hardening-001/`.

## 2026-08-21 | VEDA-MARKET-SECTOR-ROTATION-HARDENING-001

- Extended the authoritative Phase 6C sector rotation engine additively to
  `sector-rotation-1.1` with bounded constituent returns, NIFTY 50 equal-weight
  relative strength, coverage-aware 1D/5D/20D breadth, leadership/persistence,
  improvement/weakening, acceleration and explicit date alignment.
- Preserved the legacy endpoint and fields while adding facts/signals,
  leaders/laggards, limitations and evidence-quality metadata.
- Governed weighted participant allocation as `MARKET_LEVEL_CONTEXT_ONLY`; no
  unsupported sector-specific FII/DII attribution is claimed.
- No ML, prediction, EMP, RAG, Jyotish, BEBOS or Market-data ownership moved;
  evidence: `docs/current-state/veda-market-sector-rotation-hardening-001/`.

## 2026-08-21 | VEDA-MARKET-PARTICIPANT-DERIVATIVES-HARDENING-001

- Audited the installed NSE participant source schemas and preserved the
  source-versus-persisted distinction: the provider exposes instrument
  buckets, while the governed runtime retains aggregate futures participant
  OI/volume only.
- Extended the institutional-flow contract additively to `institutional-flow-1.1`
  with explicit level/change semantics, persistence direction, acceleration,
  reversal, like-for-like participant divergence and F&O/cash date alignment.
- Kept options, long/short ratios and cash-versus-derivatives normalization
  unsupported; no ML, prediction, EMP, RAG, astrology, VEDA calculation or
  BEBOS state changed.
- Evidence: `docs/current-state/veda-market-participant-derivatives-hardening-001/`.

## 2026-08-21 | VEDA-MARKET-INSTITUTIONAL-FLOW-HARDENING-001

- Extended the existing participant flow layer with explicit 1D/3D/5D/10D/20D
  windows, persistence, acceleration and reversal descriptors.
- Added a backward-compatible institutional contract and
  `/api/participant/institutional` with per-source dates, window completeness,
  evidence quality and explicit unsupported options/cash-vs-derivatives states.
- Missing cash history is no longer converted to zero in flow-score derivation;
  available ensemble components are renormalized.
- No ML, prediction, EMP, RAG, astrology or VEDA data migration changed.

## 2026-08-21 | VEDA-MARKET-INTELLIGENCE-IMPROVEMENT-001

- Added provider-local freshness/provenance metadata to formal Market,
  participant, sector, stock and corporate responses.
- Preserved missing numeric values as missing rather than silently converting
  them to zero; scheduled event dates are not treated as freshness dates.
- VEDA consumes the normalized `data_status` contract while retaining the
  legacy date-valued `freshness` field. No source/data extraction, RAG, ML,
  prediction, EMP, identity or BEBOS state changed.

## 2026-08-20 | VEDA-DOCUMENTATION-REBASELINE-001

- Recorded the transition of universal VEDA product/ecosystem documentation to
  `D:\Projects\VEDA`.
- Preserved this repository as the authoritative market-intelligence provider
  and current runtime host; no source, data or runtime migration occurred.

## 2026-08-20 | VEDA-RUNTIME-CAPABILITY-CONFIGURATION-AND-ROUTING-REMEDIATION-001

- Completed the bounded runtime capability wiring remediation from the
  predecessor exposure audit.
- Bound auxiliary capability policy to attachment use/upload, reviewed-memory
  write/retrieval, MIT repository intake, MCP provider fallback/direct access,
  voice chat/TTS and direct engine execution.
- Added explicit research subject precedence, natural-language
  Muhurta/Panchanga and AstroFinance routing, per-domain tool allowlists and an
  execution-time out-of-scope tool guard.
- The deterministic behavior matrix is 50/50 with zero intent gaps and zero
  overbroad tool cases; all 23 tools remain implemented. Full Python validation
  is 1,298/1,298, frontend Vitest is 29/29 and the build passes.
- MCP remains accurately unavailable because no provider/server is configured;
  the policy gate is nevertheless enforced. No P032, source, RAG, maturity,
  prediction, ML, Approved Core, EMP-001 or human-validation state changed.
- Evidence: `docs/current-state/veda-runtime-capability-configuration-and-routing-remediation-001/`.

## 2026-08-20 | VEDA-RUNTIME-CAPABILITY-EXPOSURE-AUDIT-001

- Completed the audit-only runtime capability exposure assessment from the
  clean RX1 baseline.
- Recorded 23 registered/implemented tools, 145 API paths / 158 operations,
  and a 50-case deterministic matrix with 42 correct routes and 8 routing
  gaps. No P0 refusal or missing-tool blocker was found.
- Recorded P1 gaps for five functionally unbound access-policy entries,
  research-vs-Jyotish precedence, natural-language Muhurta/Kundli routing,
  and overbroad specialist tool inheritance.
- No production logic, RAG, source, maturity, prediction, ML, EMP-001 or
  human-validation state changed. Proposed remediation remains not started.
- Evidence: `docs/current-state/veda-runtime-capability-exposure-audit-001/`.

## 2026-08-20 | VEDA-CONVERSATIONAL-ACCESS-CONFIGURATION-RX1-001

- Completed the narrow post-release routing/access remediation.
- Separated protected `CORE_INTERACTION` from configurable `GENERAL_CHAT` and
  made primary intent ownership deterministic with loud duplicate detection.
- Added independent `MUHURTA` and `PERSONAL_KUNDLI` routes, separated ordinary
  `ASTROLOGY` from `ASTRO_FINANCE`, and scoped tools so general Jyotish does not
  receive market signal behavior.
- Closed the full Vitest discovery condition by excluding ignored dependency
  backup trees while retaining source tests.
- Full Python validation: 1,290/1,290. Full frontend discovery: 29/29;
  production build passed. No RAG, source, maturity, prediction, ML,
  Approved Core or human-validation state changed.
- Evidence: `docs/current-state/veda-conversational-access-configuration-rx1-001/`.

## 2026-08-20 | VEDA-CONVERSATIONAL-ACCESS-CONFIGURATION-001

Started the authorized conversational-access remediation from the clean
baseline. The prior unmatched-message fallback incorrectly routed ordinary
conversation to `RESEARCH` and supplied market identity/framing; greeting
substring matching created additional false routes. The implementation adds a
`GENERAL` fallback, neutral base prompts and UI, context-aware retrieval gating,
central versioned capability access persistence/API/UI, explicit access and
telemetry states, and no-disable protected safeguards. Specialist capabilities,
maturity, RAG, Approved Core, prediction, ML, provider configuration and human
validation states remain unchanged. Final validation recorded 1,285 Python
tests and 29 frontend source tests passing; the activity is released with a
local-only frontend discovery condition caused by an ignored dependency-backup
directory. The canonical API snapshot was regenerated from 142/155 to 145/158
to include the governed configuration endpoints.

## 2026-08-19 | VEDA-AUTONOMOUS-WORK-REBASELINE-001

- Reconciled whole-programme calculation, knowledge, Muhurta, evidence,
  prediction, RAG, language, ML, human/external-gate and engineering state
  after the full-suite performance activity.
- Corrected the current next-work pointer: the older Ashtakavarga decision
  recommendation is historical because the decision and canonical RX2 raw
  remediation are already complete.
- Recorded `VEDA_NO_HIGH_VALUE_AUTONOMOUS_PROGRAMME_READY`; no duplicate or
  next programme was started, no production semantics changed, and all human,
  provider, source and evidence gates remain explicit.
- Evidence: `docs/current-state/autonomous-work-rebaseline-001/`.

## 2026-08-19 | VEDA-ENGINEERING-TEST-SUITE-PERFORMANCE-RX1-001

- Isolated the full-suite timeout root cause to unbounded P024/P025/P026
  repository inventory scans plus known RAG/model, empirical permutation and
  ADB/XML processing costs.
- Added a shared governed inventory scope with temporary-root fallback and a
  deterministic disjoint gate/profile runner. The focused inventory path
  improved from 295.49s to 39.75s; the final authoritative suite completed
  with 1,269 passed and one warning in 594.91s.
- No tests were removed, skipped, weakened or parallelized. No P032,
  calculation, prediction, PRED-M4, ML, RAG semantic, EMP-001, Approved Core,
  provider or product behavior changed. Evidence is in
  `docs/current-state/test-suite-performance-rx1-001/`.

## 2026-08-19 | VEDA-MUHURTA-REMAINING-CAPABILITY-REBASELINE-001

Completed the remaining Muhurta inventory reconciliation with
`PASS_WITH_CONDITION` and decision
`MUHURTA_REBASELINE_ACTIVITY_EXPANSION_FREEZE_NEW_EVIDENCE_REQUIRED`.
Four non-frozen candidates remain: Travel/Journey, Puja/Japa/Vrata, Property
Purchase/Registration and Medical Procedure. None passed the source-rule to
machine-predicate executability gate, so no new activity contract or empty
engine programme was created. Operational Business, Education, Vehicle and
Consecration capabilities, the frozen electional backlog, P032, Electional
Core, Personal Bala, RAG, prediction, ML and Approved Core remain unchanged.
Evidence: `docs/current-state/muhurta-remaining-capability-rebaseline-001/`.

## 2026-08-19 | VEDA-MUHURTA-ELECTIONAL-CONTRACT-REMEDIATION-RX1-001

Completed the bounded electional contract remediation with
`PASS_WITH_CONDITION` and decision
`MUHURTA_ELECTIONAL_CONTRACTS_MACHINE_PARTIAL`. The frozen Lagna,
planetary-placement and Godhuli core facts are reused without creating a
generic engine, score or production registration. T2/T3 V1 hashes remain
unchanged. House Construction, Griha Pravesha and Marriage remain blocked by
genuinely source-mandatory activity semantics; Griha first-occupancy is a
disclosed context gap and Marriage Godhuli is an optional source variant.
The stale source-count test was corrected from 13 to the authoritative 14
after confirming the legitimate tracked `VEDA-SRC-000014` witness. P032,
RAG, prediction, ML and Approved Core remain unchanged. Evidence:
`docs/current-state/muhurta-electional-contract-remediation-rx1-001/`.

## 2026-08-19 | VEDA-MUHURTA-ELECTIONAL-CORE-PRIMITIVES-001

Completed the shared electional Muhurta core-primitives activity with
`PASS_WITH_CONDITION` and decision
`MUHURTA_ELECTIONAL_CORE_MACHINE_PARTIAL`. The canonical Swiss
Ephemeris/Lahiri Lagna and planetary calculation paths are represented as
reusable, non-production factor contracts with explicit boundary and source
conditions. A deterministic Lagna transition refinement harness covers all
12 Rashi boundaries diagnostically without fixed-grid final boundaries.
Godhuli reuses the existing solar-day sunset dependency, but its interval and
source semantics remain partial and are fail-closed. T2 House and T3 Marriage
contracts and hashes were preserved. No activity runtime, P032, Personal
Bala, RAG, prediction, ML or Approved Core state changed. Evidence:
`docs/current-state/muhurta-electional-core-primitives-001/`.

## 2026-08-19 | VEDA-MUHURTA-ACTIVITY-EXPANSION-T3-001

Completed the bounded Muhurta activity-expansion T3 source-governance
activity with `PASS_WITH_CONDITION` and decision
`MUHURTA_T3_ACTIVITY_EXPANSION_SOURCE_CONTRACTS_MACHINE_PARTIAL`. The
authoritative T1/T2 inventory was reused and the House Construction/Griha
Pravesha contracts were hash-verified and frozen. Marriage Ceremony Timing
was selected as the single evidence-rich remaining candidate and received a
deterministic non-production source contract and machine-partial mapping from
Bṛhat Saṃhitā marriage context and Muhūrtacintāmaṇi witnesses. Travel,
ritual, property and medical candidates were not broadened from incomplete
evidence. No engine handoff, runtime activation, P032, Personal Bala, RAG,
prediction, ML or Approved Core change occurred. Evidence:
`docs/current-state/muhurta-activity-expansion-t3-001/`.

## 2026-08-19 | VEDA-MUHURTA-HOUSE-ELECTIONAL-FACTOR-HARDENING-001

Completed the bounded electional-factor hardening activity with
`PASS_WITH_CONDITION` and decision
`MUHURTA_HOUSE_ELECTIONAL_FACTORS_MACHINE_PARTIAL`. The existing Swiss
Ephemeris/Lahiri Ascendant and planetary paths were audited and reused only as
diagnostic calculation dependencies. The source audit did not justify a
primary, lineage-complete electional Lagna/planetary predicate contract;
Griha Pravesha construction-stage context is explicit, while first-occupancy
semantics remain a source variant. No new machine-ready contract, engine
handoff, production activation, P032, Personal Bala, RAG, prediction, ML or
Approved Core change occurred. Evidence:
`docs/current-state/muhurta-house-electional-factor-hardening-001/`.

## 2026-08-19 | VEDA-MUHURTA-ACTIVITY-EXPANSION-T2-001

Completed the bounded Muhurta activity-expansion T2 source-governance
activity with `PASS_WITH_CONDITION` and decision
`MUHURTA_T2_ACTIVITY_EXPANSION_SOURCE_CONTRACTS_MACHINE_PARTIAL`. The
authoritative T1 inventory was reused after excluding the four operational
activities. House Construction Commencement and House Entry/Griha Pravesha
now have deterministic non-production source contracts and machine-partial
factor mappings. Validated electional Lagna/planetary context is still
missing, and House Entry also requires explicit occupancy context, so no
engine handoff or runtime activation was created. Production Muhurta, P032,
Personal Bala, RAG, prediction, ML and Approved Core remain unchanged.
Evidence: `docs/current-state/muhurta-activity-expansion-t2-001/`.

## 2026-08-19 | VEDA-MUHURTA-ENGINE-ACTIVITY-EXPANSION-T1-001

Completed the authorized production Muhurta engine expansion with
`MUHURTA_T1_ENGINE_OPERATIONAL_VEHICLE_CONSECRATION_WITH_CONDITIONS`. The
existing RX1 recommendation engine and transition-aware window search now
consume the predecessor Vehicle/Conveyance and Consecration/Installation
contracts through hash-guarded Nakshatra predicates. Consecration requires an
explicit subtype; nonmatches and missing factors abstain. Source trace,
caution, consultation, categorical comparison and default capability/access
states are preserved. Business/Education behavior, P032, Personal Bala, RAG,
prediction, ML and Approved Core remain unchanged.

## 2026-08-19 | VEDA-MUHURTA-ACTIVITY-EXPANSION-T1-001

Completed the first Muhurta activity-expansion tranche with
`MUHURTA_ACTIVITY_EXPANSION_TWO_CONTRACTS_READY`. Added source-governed,
non-production machine contracts for vehicle/conveyance commencement and
consecration/installation commencement. Both reuse P032 Nakshatra facts,
retain source-witness lineage, abstain on missing or mismatched scope, and
carry explicit nonblocking gaps and caution/consultation metadata. Existing
Business, Education, Window Search, Personal Bala, P032, RAG, prediction, ML
and Approved Core state remain unchanged. The next engine-expansion activity is
authorized but was not started automatically.

## 2026-08-19 | VEDA-MUHURTA-PERSONAL-BALA-SOURCE-HARDENING-001

Completed the bounded Tara Bala and Chandra Bala source-hardening activity with
`PERSONAL_MUHURTA_SOURCE_PARTIAL`. Added source-witness mappings, explicit
non-production diagnostic contracts, independent 729/144-case oracles, variant
isolation, birth-data uncertainty and privacy contracts. Existing general
Muhurta, window search and P032 behavior remain unchanged; no personalized API,
storage, score, RAG, prediction, ML or Approved Core change occurred.

## 2026-08-19 | VEDA-MUHURTA-WINDOW-SEARCH-001

Completed the bounded transition-aware Muhurta window search with
`MUHURTA_WINDOW_SEARCH_OPERATIONAL_WITH_LIMITATIONS`. The new search endpoint
composes the frozen RX1 single-candidate engine and existing P032 splitter,
using the canonical Kundli/Swiss Ephemeris position path to calculate relevant
Tithi, Karana and Nakshatra transitions. It validates ranges and timezone
bounds, uses deterministic representatives, merges only complete semantic
equivalents, preserves source gaps and caution, returns categorical primary,
equivalent and alternative windows, and abstains for unsupported activities or
missing requirements. No scoring, personal Bala, new activity contract,
P032-math, RAG, prediction, ML, provider call or Approved Core change occurred.
Evidence: `docs/current-state/muhurta-window-search-001/`.

## 2026-08-19 | VEDA-MUHURTA-RECOMMENDATION-ENGINE-001-RX1

Completed the authorized contract-bound restart with `PASS_WITH_CONDITION`.
The RX2 Business and Education V4 contracts were independently hash-verified
and are evaluated through the existing P032 calculation and factor adapter.
The new boundary evaluates one candidate categorically, discloses nonblocking
source gaps, abstains on missing calculation dependencies and scope mismatch,
and emits caution, consultation and source trace. Default capability access is
enabled; personal Bala, scoring, ranking, prediction, ML, RAG, Approved Core
and provider calls remain unchanged. The historical blocked engine is preserved.
Evidence is in `docs/current-state/muhurta-recommendation-engine-rx1-001/`.

## 2026-08-19 | VEDA-MUHURTA-DEDICATED-CLASSICAL-SOURCE-RX2-001

Completed the bounded dedicated-source expansion with `PASS_WITH_CONDITION`
and decision `MUHURTA_BLOCKERS_RECLASSIFIED_ENGINE_READY`. The blocker audit
reclassified the prior combined Business/Education Tithi-Karana residuals as
non-blocking source gaps because neither was a hard exclusion or hard
requirement. A directly inspected Muhurtacintamani witness supplies a
conditional Education Vidyarambha/Akshararambha Tithi set `{2,3,5,6,10,11,12}`.
No Education-specific Karana set was found. A market/shop commerce passage is
retained as partial adjacent evidence and is not generalized to Business
opening/inauguration. Deterministic V4 contracts and a future, inactive
recommendation-engine handoff were recorded. P032, recommendation runtime,
RAG, Approved Core, prediction, ML, PRED-M4 and provider calls remain
unchanged. Evidence is in
`docs/current-state/muhurta-dedicated-classical-source-rx2-001/`.

## 2026-08-19 | VEDA-MUHURTA-TITHI-KARANA-SOURCE-HARDENING-RX1-001

Completed the bounded Tithi/Karana source-semantics closure audit with
`PASS_WITH_CONDITION` and decision `MUHURTA_BLOCKING_SEMANTICS_PARTIAL`.
The existing classical Bṛhat Saṃhitā witness verifies named Tithi classes and
narrow Business Karana action classes, but does not provide a passage-level
Business-opening Tithi set, Education-commencement Tithi set, or
Education-specific learning Karana set. Business Vara/Yoga is classified
`NON_BLOCKING_UNRESOLVED` because its existing contract effect is abstention,
not a mandatory or exclusion rule. Modern education tables were retained as
discovery-only and not promoted. Frozen V1/V2/V3 contracts remain unchanged;
no V4 contract, engine handoff, recommendation runtime, P032 mathematics,
RAG, prediction, ML or Approved Core state changed. Evidence is in
`docs/current-state/muhurta-tithi-karana-source-hardening-rx1-001/`.

## 2026-08-19 | VEDA-MUHURTA-RULE-EVALUATOR-CONTRACT-REMEDIATION-001

Completed the source-bound evaluator-contract remediation with decision
`MUHURTA_MACHINE_CONTRACTS_PARTIAL`. V1 contracts remain preserved and
versioned V2 artifacts bind trusted P032 fact availability plus the Education
formal-commencement scope guard to declarative predicates. Six classical
Nakshatra/Tithi-Karana action-family rules remain `SOURCE_PARTIAL` because the
governed records do not provide executable activity-specific value sets. A
small no-eval/no-exec evaluator was validated for contract dry-runs only; no
recommendation runtime, P032 mathematics, API/UI, RAG, prediction, ML or
Approved Core changed. Capability state and future configuration access state
are explicitly separated. Evidence is in
`docs/current-state/muhurta-rule-evaluator-contract-remediation-001/`.

## 2026-08-19 | VEDA-MUHURTA-RECOMMENDATION-ENGINE-001

Completed the bounded recommendation-engine conformance audit with decision
`MUHURTA_ENGINE_CONTRACT_BLOCKED`. The immutable business and education
contracts passed hash verification but contain prose conditions without
machine evaluator bindings, predicates or factor mappings. The fail-closed
gate refuses to interpret prose or invent source semantics. No recommendation
runtime, API, UI, scoring, ranking, personal Bala, P032 behavior, RAG,
prediction, ML or Approved Core state changed. Evidence is in
`docs/current-state/muhurta-recommendation-engine-001/`. A separate contract
remediation activity is required before implementation can proceed.

## 2026-08-19 | VEDA-MUHURTA-ACTIVITY-RULE-CONTRACTS-001

Completed the source-bound MVP activity contract package with
MUHURTA_PARTIAL_ACTIVITY_CONTRACTS_READY. Business opening and education
commencement have narrow ENGINE_READY_WITH_CONDITION general contracts.
Religious/spiritual ceremony remains SOURCE_HARDENING_REQUIRED because
ceremony subscopes and lineage-specific rules are incomplete. Rule contracts,
source-registry-reconciled lineage, categorical precedence, abstention,
caution, consultation, and future engine handoff are deterministic and
non-production. P032, personal Bala, scoring, ranking, recommendation
runtime, RAG, Approved Core, prediction and ML were unchanged. Evidence is
in docs/current-state/muhurta-activity-rule-contracts-001/.

## 2026-08-19 | VEDA-MUHURTA-RECOMMENDATION-GOVERNANCE-001

Completed the governance-only Muhurta advisory design with
`PASS_WITH_CONDITION` and decision
`MUHURTA_RECOMMENDATION_GOVERNANCE_READY_WITH_CONDITION`. The activity
taxonomy, risk model, categorical rule classes, precedence/conflict policy,
abstention states, source-lineage requirement, caution and consultation
standard, and future output contract are deterministic and non-production.
Business opening, education commencement, and religious/spiritual ceremony
are conditional general-mode candidates. Tara Bala, Chandrabala,
personalization, universal scoring, and high-risk medical/legal/financial
domains remain gated. P032 calculation, Shadbala, Ashtakavarga, D20, RAG,
prediction, ML, and Approved Core were unchanged. Evidence is in
`docs/current-state/muhurta-recommendation-governance-001/`.

## 2026-08-19 | VEDA-KNOWLEDGE-SHADBALA-STHANA-SOURCE-HARDENING-001

Completed the bounded Sthana Bala source-witness reconciliation with
`PASS_WITH_CONDITION` and decision
`STHANA_SOURCE_CONTRACT_PARTIALLY_RESOLVED_FREEZE`. The existing BPHS
source-witness register was reused and the five Sthana components were split
into claim-level contracts. Kendradi is remediation-ready; exact Uccha inputs,
seven-varga dignity/friendship inputs, full Ojhayugma conditions and
Sthana-Drekkana classification remain partial. Production Shadbala, the
aggregate, parallel Bala families, interpretation, prediction, ML, RAG and
Approved Core were not changed. Evidence is in
`docs/current-state/knowledge-shadbala-sthana-source-hardening-001/`.

## 2026-08-19 | VEDA-CALC-SHADBALA-COMPONENT-REMEDIATION-R1-001

Completed the contained Naisargika Bala and Dig Bala remediation with
`PASS_WITH_CONDITION` and decision
`SHADBALA_R1_NAISARGIKA_DIG_REMEDIATED_WITH_LEGACY_COMPATIBILITY`. The source
contracts are bound through runtime, contract, assertion, passage, edition,
witness and work lineage. Independent checks pass for all seven Naisargika
values and 700 Dig Bala synthetic records. Explicit historical P018-R2 routes
remain available and the aggregate remains legacy/unvalidated; Sthana, Kala,
Cheshta, Drik, interpretation, prediction, ML, RAG, D20 and Approved Core
were not changed. Evidence is in
`docs/current-state/calc-shadbala-component-remediation-r1-001/`.

## 2026-08-19 | VEDA-KNOWLEDGE-SHADBALA-SOURCE-HARDENING-001

Completed the bounded Shadbala/Bala source-witness and component-contract audit
with `PASS_WITH_CONDITION` and decision
`SHADBALA_IMPLEMENTATION_SOURCE_MISMATCH_REMEDIATION_REQUIRED`. BPHS and
Saravali witnesses reconcile the six Bala families, component formulas and
Virupa/Rupa units while exposing material current-runtime gaps in Naisargika,
Dig, Sthana, Kala, Cheshta, Drik and aggregate handling. Production Shadbala,
P018 interpretation, prediction, ML, RAG, Ashtakavarga, D20 and Approved Core
remain unchanged. Evidence is in
`docs/current-state/knowledge-shadbala-source-hardening-001/`.

## 2026-08-19 | VEDA-KNOWLEDGE-D20-SOURCE-HARDENING-001

Completed the bounded D20/Vimshamsha source-hardening audit with
`D20_SOURCE_CONTRACT_PARTIALLY_RESOLVED_FREEZE`. The BPHS Ch.6.17-20 witness
resolves twenty 1°30′ divisions, movable/fixed/dual category starts and deity
list scope. It does not state a complete destination-sign sequence, counting
direction or deity-to-destination mapping. A deterministic non-production
partial contract candidate and 240-row diagnostic matrix were recorded; the
current sequential route remains an explicitly separated implementation
inference, the generic route remains legacy-only, and no D20 runtime,
interpretation, RAG, prediction, ML, Ashtakavarga or Approved Core change
occurred. Evidence is in
`docs/current-state/knowledge-d20-source-hardening-001/`.

## 2026-08-19 | VEDA-KNOWLEDGE-SOURCE-WITNESS-STANDARD-001

Operationalized the reusable source-witness governance standard with
conditions. The implementation extends the existing P002 registry architecture
with deterministic work/witness/edition/passage/layer/assertion/variant,
contextual authority, rights, dependence, conflict, lineage and supersession
metadata; a lightweight validator; a non-mutating legacy adapter; and bounded
Ashtakavarga and D20 pilots. No source books, mass migration, RAG rebuild,
calculation, prediction, ML or Approved Core change occurred. Evidence is in
`docs/current-state/knowledge-source-witness-standard-001/`.

## 2026-08-19 | VEDA-CALCULATION-LANE-REBASELINE-001

Completed the post-RX2 calculation-lane audit with `PASS_WITH_CONDITION`. The
32-family inventory, maturity matrix, source-readiness matrix, consumer map,
stop/defer register and bounded next-programme decision are deterministic and
preserve the existing calculation, evidence and activation boundaries. The
recommended `VEDA-KNOWLEDGE-SOURCE-WITNESS-STANDARD-001` source-governance
activity is evidence-ready but was not automatically started. No production
calculation, RAG, prediction, ML or Approved Core state changed. Evidence is
in `docs/current-state/calculation-lane-rebaseline-001/`.

## 2026-08-19 | VEDA-CALC-ASHTAKAVARGA-REMEDIATION-RX2-001

Completed the canonical BPHS V2 raw BAV/SAV production remediation with
`ASHTAKAVARGA_V2_RAW_RUNTIME_REMEDIATED_WITH_LEGACY_COMPATIBILITY`.
The production default is now `ASHTAKAVARGA_RAW_BPHS_PRIMARY_V2`, exposed as
`P018-BAV-BPHS-V2` and `P018-SAV-BPHS-V2`, with explicit Lagna BAV and ordinary
planetary SAV excluding Lagna. The source table conforms exactly across 768/768
cells, and an independent source-derived oracle matches 99/99 deterministic
charts for planetary BAV, planetary SAV, Lagna BAV and combined output. The
legacy `P018-R2-BAV-001` / `P018-R2-SAV-001` route remains explicit for replay;
it is not the default. Reductions remain deferred, external numerical oracle
coverage is unavailable, and interpretation/prediction/ML/Approved Core remain
gated. Evidence is in
`docs/current-state/calc-ashtakavarga-remediation-rx2-001/`.

## 2026-08-19 | VEDA-CALC-ASHTAKAVARGA-CONTRACT-RX2-001

Accepted the source-consistent Ashtakavarga V2 contract with condition.
`ASHTAKAVARGA_RAW_BPHS_PRIMARY_V2` is now the canonical raw source contract,
frozen at contract hash
`084E19B2D61880066A503E1CED38810CA9D51962354A9520DD2E5E5946279A62` and
matrix hash `0B7A869F3A3682A3BFFADA28E82AC23DC96EFE7E6FF3763997317C5050EE159D`.
It defines 336 planetary, 49 Lagna and 385 combined semantics; 337/386 remain
modern implementation-witness values, not canonical BPHS invariants. V1 was
not edited and remains historically superseded as an invalid hybrid.
Phaladeepika's seven variant pairs and Varahamihira alternative remain
isolated. Runtime binding was completed by the subsequent RX2 remediation;
the contract remains the immutable source boundary. No reductions, RAG,
prediction, ML or Approved Core state changed. Evidence is in
`docs/current-state/calc-ashtakavarga-contract-rx2-001/`.

## 2026-08-19 | VEDA-CALC-ASHTAKAVARGA-INVARIANT-RX-001

Completed the source-invariant reconciliation with `PASS_WITH_CONDITION`.
The 768-cell BPHS matrix was frozen and independently reconstructed from the
source-only transcription: both methods compute 336 planetary points, 49 for
Lagna and 385 combined. The retained Phaladeepika main witness was audited
across all 56 planetary pairs and independently totals 336, while preserving
its pair-level and Varahamihira variants. The modern vendor 337/386 display is
not direct BPHS or KNR numerical proof. The prior V1 contract is therefore
classified as `ASHTAKAVARGA_CURRENT_CANONICAL_IS_INVALID_HYBRID`; a
non-production 336/49/385 V2 candidate was recorded without mutating V1 or
production code. No reductions, prediction, ML, PRED-M4, RAG, Approved Core or
external source data changed. Evidence is in
`docs/current-state/calc-ashtakavarga-invariant-rx-001/`.

## 2026-08-19 | VEDA-CALC-ASHTAKAVARGA-REMEDIATION-001

Started the authorized raw BAV/SAV production remediation and stopped at the
programme-mandated contract-consistency gate. The frozen contract hash and the
768-cell source-matrix hash both verify, but the matrix totals 336 planetary
points and 385 with Lagna while the contract requires 337 and 386. No source
cell was changed from code assumptions; no production calculation, reduction,
prediction, ML, PRED-M4, RAG or Approved Core state changed. Evidence is in
`docs/current-state/calc-ashtakavarga-remediation-001/`.

## 2026-08-19 | VEDA-CALC-ASHTAKAVARGA-NORMALIZATION-RX2-001

Completed the controlled Ashtakavarga normalization and K.N. Rao
implementation-witness reconciliation with `PASS_WITH_CONDITION`. Lawful
official Journal/BVB/Google Books routes verified the practitioner lineage;
full 1985-86 and 1998 article text was not accessible. A page-inspected modern
vendor witness records 337 planetary points, a 49-point Lagna row and 386 as a
combined display. A BPHS-primary raw contract specification now separates
planetary SAV=337 from optional combined 386, governs Lagna contributor/target,
self contribution, node exclusion, polarity and raw/reduced stages. Bṛhat
Jātaka and Saravali remain controlled but numerically unresolved and Jataka
Parijata remains reference-not-verified; reductions remain deferred. No
production Ashtakavarga, P018, D20, P032, prediction, ML, RAG, Approved Core or
raw-book change occurred. Evidence is in
`docs/current-state/calc-ashtakavarga-normalization-rx2-001/`.

## 2026-08-19 | VEDA-CALC-ASHTAKAVARGA-CROSSSOURCE-RX-001

Completed the bounded classical cross-source Ashtakavarga reconciliation with
`PASS_WITH_CONDITION`. Five named witnesses were registered and a deterministic
3,840-cell matrix preserves source-specific values and `NOT_STATED` states.
BPHS and Phaladeepika were independently encoded and compared across 56 common
planetary target/contributor pairs and 96 synthetic charts. Phaladeepika retains
an explicit Varahamihira Jupiter/Moon variant and a seven-planet SAV statement;
Saravali's accessible transcription is incomplete and uses reversed descriptive
Bindu/Rekha polarity; the accessed Jataka Parijata page does not provide the
full text. The final decision is
`ASHTAKAVARGA_TEXTUAL_AMBIGUITY_BLOCKS_REMEDIATION`. No production BAV/SAV,
P018, D20, P032, prediction, ML, RAG, Approved Core or raw-book change occurred;
`VEDA-CALC-ASHTAKAVARGA-REMEDIATION-001` remains not started. Evidence is in
`docs/current-state/calc-ashtakavarga-crosssource-rx-001/`.

## 2026-08-19 | VEDA-EVIDENCE-INDIA-ACCESS-RX-001

Completed the bounded India birth-data source reconciliation with
`PASS_WITH_CONDITION`. Official BVB/K.N. Rao, ICAS, Shodhganga, Delhi CRS,
DPDP/RBD/RTI and ICMR sources were audited; BVB's 50,000+ statement remains a
reported collection claim while 150,000 is not verified, no centralized ICAS
dataset was established, and the current Delhi Form No. 1 does not establish a
standard TOB field. A hospital/medical-college route is the leading design-only
option subject to institutional, ethics, privacy and legal approval. BVB, ICAS,
hospital and Delhi metadata packs were prepared but not sent. No personal data,
scraping, RTI submission, provider contact, astrology, scoring, ML, RAG,
prediction, PRED-M4 or production change occurred. Evidence is in
`docs/current-state/evidence-india-access-rx-001/`.

## 2026-08-19 | VEDA-EVIDENCE-OGDB-MULLER-VERIFY-001

Completed the bounded, outcome-blind Müller/AFD documentary verification pilot with
`PASS_WITH_CONDITION` and decision
`MULLER_MANUAL_VERIFICATION_REQUIRED_FOR_SCALE`. The official German Dynasties
and French Académie de Médecine source archives were extracted at 1,145 and 1,083
records respectively. A deterministic feature-blind 25+25 sample was frozen;
Müller source matching was recorded, while record-level civil/archive inspection,
canonical ADB overlap and documentary rights adjudication remain manual or
unresolved. No empirical frame, POSITION_END lookup, astrology, feature scoring,
ML, prediction, RAG, production, Approved Core or raw-data change occurred. The
four compact-format German rows and three inherited French MUID prefixes are
preserved as source-lineage conditions. Evidence is in
`docs/current-state/evidence-ogdb-muller-verify-001/`.

## 2026-08-19 | VEDA-EVIDENCE-OGDB-SUBCOHORT-RX-001

Completed the source-only OGDB subcohort audit with `PASS_WITH_CONDITION` and
decision `OGDB_SOURCE_DIVERSITY_USEFUL_BUT_SCALE_LIMITED`. Official OGDB
statistics and source-family metadata were reconciled; LERRCP and Müller/AFD
were separated from Cura, New Alchemy and Wikidata derivative/enrichment
lineages. The existing bounded 1,000-record pilot remains
`RESEARCH_ONLY_NO_EVENT`; record-level source-document sampling, canonical ADB
overlap mapping and source-document rights scope remain unresolved. No
POSITION_END lookup, astrology, feature scoring, ML, prediction, RAG,
production, Approved Core or raw-data change occurred. Evidence is in
`docs/current-state/evidence-ogdb-subcohort-rx-001/`.

## 2026-08-19 | VEDA-CALC-ASHTAKAVARGA-DECISION-001

Completed the bounded Ashtakavarga source-contract equivalence decision with
`PASS_WITH_CONDITION`. The independent evaluator covered the governed 768-cell
BPHS target/contributor matrix and a deterministic 96-chart comparison. The
current target-only BAV implementation mismatched 268 of 595 physically
comparable cells, and all 96 SAV comparisons differed. Lagna target handling,
self-contributor policy and reduction stages remain explicit gaps. Decision:
`ASHTAKAVARGA_REMEDIATION_SPEC_READY`; no production calculation, prediction,
ML, PRED-M4, RAG or Approved Core change occurred. Evidence is in
`docs/current-state/calc-ashtakavarga-decision-001/`.

## 2026-08-19 | VEDA-EVIDENCE-ADB-ACCESS-RX-2026-001

Reconciled the current official Astro-Databank access policy and prepared a
human-ready qualified-researcher/provider-route request pack. The 2026 public
full export contract and ZIP are suspended; the C sample remains available;
research-tool guest, partial, full, and special-permission routes are separate.
No application, purchase, provider call, download, scraping, raw ADB staging,
R2 activation, RAG, ML, prediction, PRED-M4 or production change occurred.
Evidence is in `docs/current-state/evidence-adb-access-rx-2026-001/`.

## 2026-08-19 | VEDA-EVIDENCE-POSEND-R2-FRAME-001

Completed the lawful prospective POSITION_END R2 candidate-frame and
exhaustion audit with `PASS_WITH_CONDITION`. The existing 114-subject R1 frame
was fully screened, producing 4 exact-day eligible events and no new R2
subjects. Existing ADB, OGDB, calculation benchmark, synthetic, consent and
legacy lanes were classified with source-independence and duplicate controls.
OGDB remains outcome-free mechanics/prevalence-only; no new lawful independent
event-ready frame was established. Decision:
`R2_FRAME_BLOCKED_FORMAL_ACCESS_REQUIRED`. The prepared Astro-Databank formal
access route remains unsent and human-gated. No event acquisition, astrology,
feature values, scoring, ML, production, RAG, Approved Core or PRED-M4 change
occurred. Evidence is in
`docs/current-state/evidence-posend-r2-frame-001/`.

## 2026-08-19 | VEDA-EVIDENCE-POSEND-DESIGN-FREEZE-001

Completed the feature-blind formal public-role-end study-design freeze.
Protocol `POSEND_FORMAL_ROLE_END_PROTOCOL v1` freezes exact DAY effective role
ends, a within-subject matched risk-set design, four future controls per event,
a 14-day exclusion/separation policy, conditional matched odds ratios, Holm
family-wise control, MESI scenarios, protected split rules, source-diversity
gates and the R2 acquisition protocol. The four-subject R1 pilot remains
design-feasibility only and was not scored. Formal ADB access is high-value for
scale but no request was submitted. No astrology, feature scoring, ML, PRED-M4,
production, RAG, Approved Core or R2 acquisition changed. Evidence:
`docs/current-state/evidence-posend-design-freeze-001/`.

## 2026-08-18 | VEDA-EVIDENCE-POSEND-ACQ-R1

Completed the bounded, feature-blind, source-first POSITION_END acquisition.
The frozen ADB birth frame contains 114 subjects. Four exact-day formal
public-role-end events were accepted from official institutional sources, with
eight pre-event controls generated inside role intervals. A deterministic 3/1
validation/holdout split and power-readiness record were frozen. The result is
pilot-ready but not confirmatory: source dependence and small sample size remain
material limitations. No astrology calculation, feature scoring, ML, PRED-M4,
production, RAG, Approved Core or raw provider data changed. Evidence:
`docs/current-state/evidence-posend-acq-r1/`.

## 2026-08-18 | VEDA-EVIDENCE-POSEND-REBASELINE-001

Completed the feature-blind POSITION_END evidence redesign from the roadmap
rebaseline. The authoritative 20-subject cohort and 14/6 validation/holdout
split were recomputed and preserved. All 20 event records remain YEAR precision;
the current retirement labels are governed as inferred career ends pending a
formal effective-role ontology. Source provenance is 2 Tier A, 7 Tier B and 11
Tier C, with 18 records in one Wikipedia-derived dependence cluster. Bounded
source review produced no honest day/month upgrade and identified one unresolved
event-definition conflict. No role-start risk intervals or final control dates
were generated. Decision: `POSEND_EXPLORATORY_ONLY_REACQUIRE_REQUIRED`; the
next candidate `VEDA-EVIDENCE-POSEND-ACQ-R1` is not started. No astrology,
feature scoring, ML, PRED-M4, production, RAG, Approved Core or raw provider
data changed. Evidence: `docs/current-state/evidence-posend-rebaseline-001/`.

## 2026-08-18 | VEDA-ROADMAP-REBASELINE-001

Completed the repository-derived post-foundation VEDA rebaseline. The current
programme inventory now separates calculation, knowledge, source, empirical,
predictive, production and language maturity; human/external gates and
stop-work areas are explicit; stale P030/P029 current references were corrected
without rewriting history. The generated Barh Nominatim city-cache row was
validated and committed as a reference-data change. Split validation passed
157/157; a bounded combined evidence/language attempt timed out and remains
recorded as `TIMEOUT`, not pass. RAG and Approved Core were unchanged, and no
new feature, prediction, ML, language, Muhurta or external-access activity was
started. Evidence: `docs/current-state/roadmap-rebaseline-001/`.

## 2026-08-18 | VEDA-LANG-002-HI-SOURCE-VALIDATION-001

Completed the Hindi external-reference validation with `47_ACCEPT_2_CHANGE_0_UNSURE`.
Applied only the authorized Muhurta safety and canonical-English fallback wording
corrections; the proposed `स्रोत-संदर्भ` change was withdrawn and `स्रोत उद्धरण`
was preserved. Hindi entries are now `SOURCE_REVIEWED`, while Human Reviewed,
Approved Presentation and Production Hindi remain zero/unauthorized. Graha IAST
metadata is recorded separately from retained legacy Roman aliases. No RAG,
calculation, prediction, ML, PRED-M4 or other language-pack state changed.

## 2026-08-18 | VEDA-LANG-002-HI-REVIEW-PACK-001

Generated the bounded 49-entry Hindi human-review pack from the committed
VEDA-LANG-002-HI-001 English/Hindi values. The Markdown and CSV artifacts are
review-only; no Hindi translation, locale/runtime behavior, calculation,
prediction, RAG, or production-authority state changed. Human Reviewed and
Approved Presentation remain zero, and Production Hindi remains unauthorized.

## 2026-08-18 | VEDA-LANG-002-HI-001

Completed the first non-English content locale with `PASS_WITH_CONDITION`.
The Hindi pack covers all 49 current governed English keys, preserves the 33
canonical Jyotisha IDs, adds Devanagari terminology and locale-scoped aliases,
and passes semantic, negation, certainty, source-citation, Unicode and
determinism checks. All Hindi entries remain machine-draft/review-pending;
human review is required before production authority. No other locale,
calculation, prediction, ML, PRED-M4, RAG or production semantic changed.

## 2026-08-18 | VEDA-LANG-002-MULTILINGUAL-FOUNDATION-001

Completed the language-neutral multilingual foundation with
`PASS_WITH_CONDITION`. The implementation adds a deterministic canonical term
registry, English baseline locale pack, explicit locale fallback/missing
states, structured fact/display separation, source-citation preservation,
certainty/negation safety checks, Unicode-safe JSON serialization and coverage
reporting. LANG-001 expression understanding, ChatEngine/COMM boundaries,
Jyotisha semantics, P032 foundation-only gates, D20 interpretation gating,
Ashtakavarga research-only status, RAG, prediction, ML and provider-call
boundaries remain unchanged. No target language was guessed; additional pack
selection and human/source review remain open. The unrelated city-coordinate
working-tree edit was preserved and excluded from staging.

## 2026-08-18 | VEDA-P032-MUHURTA-FOUNDATION-001

Completed the bounded Muhurta foundation with `PASS_WITH_CONDITION`. The
existing solar-day foundation was extended with deterministic five-limb
Panchanga facts, explicit half-open angular boundary policy, event taxonomy,
source-to-code traceability, inactive atomic rule metadata and unscored
transition-window splitting. Existing Bṛhat Saṃhitā event families remain
scoped and disabled; Tara Bala, Chandra Bala, composite scoring, ranking and
recommendations remain gated because operative source formulas were not
verified. No Prashna, prediction, ML, PRED-M4, RAG or Approved Core change
occurred. The pre-existing city-coordinate working-tree edit was preserved.

## 2026-08-18 | VEDA-CALC-JYOTISHA-CORE-001

Completed the governed Jyotisha core calculation audit with `PASS_WITH_CONDITION`.
The phase added source/variant matrices and independent deterministic fixtures for
D1/Rashi, implemented Vargas, Vimshottari/Antardasha and the rule engine. The
Varga grid covers 2,220 cases; focused component suites pass, and inherited Silver
109/109 and Stress 7,022/7,022 results remain stable. Ashtakavarga is retained as
`UNVALIDATED` beyond its internal target-sign invariant, while D20 destination
mapping remains evidence-qualified and D20 interpretation remains gated. The full
repository suite timed out at the 15-minute bound and is not reported as a pass.
No production, predictive, ML, PRED-M4, RAG or Approved Core change occurred.
Raw local validation inputs remain ignored and uncommitted.

## 2026-08-18 | VEDA-CALC-SIDEREAL-ASC-TZ-001

Completed the bounded independent Lahiri/Nirayana, Ascendant and historical-time
validation with `PASS_WITH_CONDITION`. The official IMD/PAC Indian Astronomical
Ephemeris 2026 was inspected at edition/page level and supplied a bounded
ayanamsha/Nirayana convention check; full all-body independent sidereal authority
remains partial because frame, time-scale and apparent/geometric equivalence are
not completely resolved. A fixed 120-case independent tropical Ascendant corpus
passed 120/120 within 0.05 degrees, while inherited runtime/reference boundary
cases remain governed by an explicit boundary policy and were not silently
migrated. A 64-case timezone corpus records tzdata 2025.2, pre-standard LMT,
nonexistent DST gaps and ambiguous folds without false precision. The stale
OpenAPI contract snapshot was regenerated through its canonical generator to
140 paths/153 operations. No production chart, D20 interpretation, prediction
or ML activation occurred. The unified RAG snapshots were deterministically
regenerated because the current P013 capability export changed governed
capability records; no new RAG store or trust-zone promotion occurred. Raw
provider material remains uncommitted.

## 2026-08-18 | VEDA-CALC-ORACLE-001

Completed the independent calculation-oracle activity with `PASS_WITH_CONDITION`.
The local astronomy policy now explicitly selects MOSEPH and rejects an
unauthorized returned backend. NASA/JPL Horizons geometric tropical vectors
provided an independent comparison for 72 fixed timestamps and seven bodies:
504/504 comparisons passed. Explicit Lahiri initialization reproduced the
frozen P004 Ascendant references; the known runtime/reference boundary sign
flips remain documented rather than patched. Seven timezone cases preserve
resolved, ambiguous-fold and unresolved-gap states. Goldset A/B/C counts,
D20 interpretation, prediction, ML, PRED-M4, production, RAG and Approved
Core remain unchanged. Raw ADB data remains local/ignored.

## 2026-08-18 | VEDA-CALC-GOLDSET-001

Completed the calculation-only benchmark activity. The existing P004 fixtures
remain diagnostic `GOLD_C` because the reference and runtime both use
pyswisseph: 23 of 25 cases pass and two known Ascendant boundary cases remain
unresolved. The adjudicated ADB input layer contains 109 records (32 Tier A,
77 Tier B), and the combined ADB/OGDB stress corpus completed 7,022/7,022
calculations with no invariant failures. A deterministic ordering defect in
set-derived yoga output was fixed and regression-tested; compact ADB
coordinates, documentary unknown-time placeholders and malformed-date handling
were made explicit. No raw provider data, outcome fields, ML, prediction,
PRED-M4, production, RAG or Approved Core change occurred. Evidence is in
`docs/current-state/calc-goldset-001/`.

## 2026-08-17 | VEDA-EVIDENCE-ADB-SOURCE-DIVERSITY-001

Completed the bounded unknown-source resolution and source-diversity stop/go
audit. The 1,358-record UNKNOWN frame was frozen and resolved with separate
provider, collector, publication and original-document provenance levels. A
non-overlapping capped sample of 240 produced zero new Tier A/B records; the
verified pool remains 114 and the outcome-blind source-diverse bound remains
27. Free-sample use is limited to method development and formal ADB access is
required for scale. No event corroboration, astrology, ML, PRED, production,
recruitment, raw-data commit or RAG ingestion occurred.

## 2026-08-16 | VEDA-EMP-POSEND-ACQ-001 INDEPENDENT COHORT ACQUISITION

Acquired and froze 20 new birth-first, chart-ready `POSITION_END` subjects for
the immutable EMP-FEATURE-003 family. The family hash was verified before
acquisition; 14/6 validation and holdout subjects, protected holdout metadata,
source/event hashes and unscored controls were frozen. No feature values,
event-level inference, composition, ML, production, RAG, Approved Core or
PRED-M4 change occurred. The next authorized activity is
`VEDA-EMP-FEATURE-003-R1`.

Independent review also corrected the stale EMP-FEATURE-003 outcome-free
prevalence artifact by regenerating it from the frozen contracts; no outcome
data or production behavior was involved.

## 2026-08-16 | VEDA-EMP-FEATURE-003 NEW EVENT-FAMILY FREEZE

Selected `POSITION_END` as the highest-scoring new event family before any
feature evaluation. Five atomic event-specific contracts were frozen and
outcome-free POP-001 prevalence was completed. The available source feed has
only four previously exposed subjects and seven end events, so those records
remain `LEGACY_SECONDARY`; the independent primary cohort, holdout, controls
and permutations are blocked rather than fabricated. No POSITION_START
reopening, composition, ML, production, RAG, Approved Core or PRED-M4 change
occurred. Evidence is in `docs/current-state/emp-feature-003/`.

## 2026-08-16 | VEDA-EMP-FEATURE-002 INDEPENDENT POSITION-START REPLICATION

Completed the independent replication of the five frozen EMP-FEATURE-001
Mahadasha/D1 feature contracts. A birth-first cohort of 20 distinct
`POSITION_START` subjects was frozen with 14 validation and 6 holdout subjects,
fixed matched controls, event-shuffled permutations and subject-event
permutations. Every feature replicated `NO_ASSOCIATION`; no feature became
promising and no composition, ML, production, RAG, Approved Core or PRED-M4
change occurred. Evidence is in `docs/current-state/emp-feature-002/`.

## 2026-08-16 | VEDA-PRIM-011-RX FINAL SOURCE-SCOPE AUDIT

The final targeted source audit could not define PRIM-011’s natal target,
relationship, strength rule, event scope or timing granularity. Calculation
readiness is preserved, but the primitive remains
`SOURCE_SCOPE_UNRESOLVED_AFTER_CALCULATION_READY`. No evaluator, prevalence,
composition, production or RAG change occurred; timing rebaseline is next.

## 2026-08-16 | VEDA-TRANSIT-FND-001 HISTORICAL TRANSIT FOUNDATION

Extended the existing Swiss Ephemeris/Lahiri transit layer with a factual
Jupiter/Saturn historical position API and deterministic daily artifact across
the POP-001-derived observation range. Independent reference validation passed.
PRIM-011 is calculation-ready but source scope remains pending; no prevalence,
interpretation, production, RAG or Approved Core change occurred.

## 2026-08-16 | VEDA-PRIM-RX-001 TARGETED SOURCE RESOLUTION

Attempted bounded source resolution for all six source-blocked conditional
timing primitives, beginning with PRIM-003 and falling back through the
remaining candidates. No exact source-complete deterministic contract was
found; no prevalence, empirical study, composition or production change was
authorized.

## 2026-08-16 | VEDA-POP-002 CONDITIONAL PRIMITIVE AUDIT

Condition-audited the seven `IMPLEMENTABLE_WITH_CONDITION` timing primitives
against immutable POP-001. Six remain blocked by unresolved source precision or
method validation and one requires historical transit inputs. No conditional
primitive entered prevalence testing, no useful primitive or composition was
authorized, and production, RAG, Approved Core and PRED-M4 remain unchanged.

## 2026-08-16 | VEDA-POP-001 OUTCOME-FREE TIMED-CHART POPULATION

Built `VEDA-POP-OGDB-001` v1.0.0 from official OGDB source-order records. The
population contains 1,000 usable timed charts with source coordinates,
source-derived historical offsets, D1 facts, P016 Vimshottari timing facts,
canonical chart hashes and an explicit no-outcome invariant. The two
implementable timing primitives were audited at 100% activation and 100%
time-weighted prevalence, classified `TOO_COMMON` for study design. No
composite signal, outcome join, production change, RAG rebuild, PRED-M4
upgrade or Approved Core promotion occurred.

## 2026-08-16 | VEDA-KNOW-TIMING-002 TIMING PRIMITIVE FRAMEWORK

Established the single `VEDA_TIMING_PRIMITIVE_REGISTRY` with 17 research-only
entries covering Dasha, Antardasha, natal linkage, transit, dignity, aspect,
obstruction and termination categories. Vimshottari period mechanics are
source-validated at calculation level; event-related components remain narrow
or partial. No outcome-free prevalence audit was run because the available OGDB
export lacks complete chart inputs. No composite signal, production change,
RAG rebuild, PRED-M4 upgrade or Approved Core promotion occurred.

## 2026-08-16 | VEDA-KNOW-TIMING-001 CLASSICAL EVENT-TIMING EXPANSION

Completed a deep source expansion across BPHS, Phaladeepika and accessible
classical source families. BPHS passages support conditional Dasha results and
Antardasha mechanics; Phaladeepika supports a narrow house-lord transit-success
condition and separate high-stakes transit timing material. These components
remain distinct from modern event definitions. No new source-governable event
signal was established, and no empirical fitting, production change, RAG
rebuild, PRED-M4 upgrade or Approved Core promotion occurred.

## 2026-08-16 | VEDA-SIGNAL-003 THIRD-SIGNAL VIABILITY GATE

Completed the education-first third-signal search and its ordered fallbacks:
career commencement, relocation/foreign residence, and property acquisition.
Existing source audits and targeted classical review left all four families
`SOURCE_PARTIAL`; generic educational/profession material did not establish a
deterministic event-specific timing method. Success path B was recorded:
`COMPLETED_NO_VIABLE_THIRD_SIGNAL`. No signal implementation, outcome-blind
prevalence run, signal-specific case acquisition, production change, PRED-M4
upgrade, RAG rebuild, or Approved Core promotion occurred.

## 2026-08-16 | VEDA-SIGNAL-002 SECOND SOURCE-GOVERNABLE SIGNAL

Completed deeper source expansion after the EMP-050 marriage replication.
Marriage v1 remains frozen and retired from active primary testing. A narrow,
research-only progeny occurrence signal was frozen before outcome inspection:
`VEDA-SIGNAL-PROGENY-OCCURRENCE-001` v1.0.0, using BPHS D1 fifth-lord/Jupiter
structural conditions plus the explicit Jupiter Mahadasha/Sun Antardasha
child-birth timing lane. D7 remains excluded, no medical or fertility claim is
made, and signal-specific cases remain 0, so no pilot has started. Education,
career commencement, relocation and property remain SOURCE_PARTIAL. No
production, PRED-M4, RAG or Approved Core change occurred.

## 2026-08-16 | VEDA-EMP-050 REPLICATION SIGNAL 002

Completed the authorized marriage 50-case replication and second-signal
search. The original 25 and independent new 25 were scored separately and
combined descriptively; the new cohort did not reproduce the original
separation (`event-control +0.02`, `event-base -0.0815`). The bounded result is
`NO_SEPARATION_AT_EMP025` / `NON_REPLICATING_PILOT_SIGNAL`, not disproof or
validation. Progeny, education, career commencement, relocation and property
remain `SOURCE_PARTIAL`, so no second signal was frozen. Production, PRED-M4,
RAG, Approved Core and prospective status remain unchanged.

## 2026-08-16 | VEDA-EMP-MARRIAGE-025 REPLICATION

Completed the independent 25-case marriage-signal replication. Twenty-six
birth/event candidates were screened from the expanded OGDB feed; 25 were
eligible and chart-ready and one was excluded for missing birth time. The
frozen signal hash and research-only boundary were preserved. Design and
validation showed descriptive separation, but the 10-case holdout did not;
the combined result is not a predictive-validity claim. PRED-M4, production,
RAG, Approved Core and signal doctrine remain unchanged.

## 2026-08-16 | VEDA-EMP-MARRIAGE-010 CONTROL SCORING REPAIR

Completed independent matched-control and base-time scoring for the ten-case
sanity pilot. Corrected a visible-rate boundary bug that had included the
unsealed holdout, added split metrics and deterministic assertions, and
classified the primary design-plus-validation view as `NO_SEPARATION`.

## 2026-08-16 | VEDA-EMP-050 SIGNAL SEARCH CHECKPOINT

Started the two-lane EMP-050 programme. Existing marriage, progeny, education,
career, business, relocation, property, retirement, health and death families
were audited against current governance; none is yet source-governable for a
deterministic pilot signal. Added a provenance-only event-first acquisition
helper that forbids chart-fit selection. EMP-025 remains sealed and EMP-050
acquisition continues at 25/50.

## 2026-08-16 | VEDA-TIMING-SIGNAL-001

Audited existing VEDA timing/career knowledge and targeted classical
profession, authority, government-favor, loss-of-position and Dasha/Antardasha
passages. The evidence is partial and translation-dependent; no reproducible
modern public-role signal was established for position starts, position ends,
appointments or election wins. The decision is
`NO_SOURCE_GOVERNABLE_PUBLIC_ROLE_SIGNAL`; EMP-025 remains unscored and sealed,
while EMP-050 acquisition continues.

## 2026-08-16 | VEDA-EMP-025 METHOD PILOT GATE AUDIT

Verified the frozen 25-case corpus and identified 15 public-role events for
the primary study. The pilot recorded the P016 Vimshottari facts contract but
stopped before scoring because no source-governed event-specific public-role
signal exists. Design, validation and holdout scoring were not run; the
holdout remains sealed. Next priority is targeted timing-signal source
validation. No production, RAG, Approved Core or predictive-maturity change.

## 2026-08-16 | VEDA-EMP-025-R3 FINAL GATE AND METHOD PILOT HANDOFF

Added four officially sourced year-precision public-office transition cases
for George Ariyoshi and Cecil Andrus. EMP-025 now has 25 eligible and
chart-ready cases across five event classes, 16/25 official or strongly
corroborated events, frozen 5/4/4 subject splits, and a deterministic corpus
hash. The narrow method-pilot handoff is launched with holdout protection;
no pilot result or predictive-maturity upgrade is claimed.

## 2026-08-16 | VEDA-EMP-025-R2 CORPUS COMPLETION CHECKPOINT

Converted three high-priority public-office candidates into multi-event cases.
The corpus reached 21 eligible and chart-ready cases, five event classes, and
12/21 official or primary-source-backed events (57.1%). Subject-level splits
were rebalanced to 5/4/4. The method pilot remains blocked only by the
25-case count gate.

## 2026-08-16 | VEDA-EMP-025-R1 DIVERSITY RECOVERY CHECKPOINT

Changed empirical acquisition to preserve multiple independently documented
events per subject. The shared registry increased from 10 to 12 eligible
cases, adding `POSITION_START` and `POSITION_END`; all 12 are chart-ready.
The diversity gate remains open because death is still 10/12 and no Indian
documentary case has been established. Added non-astrological acquisition
ranking and continued to block method comparison.

## 2026-08-16 | VEDA-EMP-025 CORPUS READINESS

Established the EMP-025 pre-pilot gate at 10 eligible historical cases with
10 governed D1 chart snapshots. The corpus remains conditional: one event
class, nine Wikidata-only event records, and insufficient case diversity for
method evaluation. Subject-level splits and negative/control designs are
frozen; BAV/SAV remain research-only and inactive.

## 2026-08-16 | VEDA-EMP-010 FIRST-TEN-SANITY

Reached 10 shared CaseRegistry empirical cases and ran the deterministic first-
ten sanity gate. The gate passes with conditions: all events are currently
death events, nine use referenced Wikidata-only event evidence, and chart-fact
generation remains pending governed coordinate resolution. No accuracy claim or
rule tuning was performed.

## 2026-08-16 | VEDA-EMP-EVENT-001 EVENT_ACQUISITION

Expanded the official OGDB research cohort to 250 records, resolved two
public identities, enriched two subjects with source-traceable objective
events, and ingested `VEDA-EMP-CASE-001` into the shared CaseRegistry. One
additional subject remains excluded for unresolved timezone. No chart-based
selection, predictive result, or BAV/SAV activation was performed.

## 2026-08-16 | VEDA-RM-002 ASHTAKAVARGA DEFECT CLOSURE

Corrected the BAV target-sign distribution defect and added a deterministic
target-sign sensitivity regression. BAV/SAV remain unvalidated and inactive
for interpretation, prediction, empirical evidence, and Approved Core use;
source provenance and method validation remain pending.

## 2026-08-16 | VEDA-RM-002 EMPIRICAL_INPUT_PREPARATION

Added a replayable Wikidata identity-enrichment adapter for the OGDB research
feed. It requires exact birth-date, place, and occupation agreement, preserves
original references, rejects ambiguous joins, and leaves the shared empirical
case count at zero because no dated outcome or leakage review was added.

## 2026-08-16 | VEDA-COMPLETE-001 EMPIRICAL FEED PILOTS

Profiled 25 timed Open Gauquelin Database records under the published
CC-BY-SA-4.0 terms and preserved them as research-only birth records. A
bounded Wikidata Query Service test timed out; no identity join, event,
outcome, empirical case, or calibration count was created. The shared case
registry remains the only ingestion path.

## 2026-08-16 | VEDA-RM-002 ASHTAKAVARGA_VALIDATION

Added a governed Ashtakavarga source-contract boundary and a non-promotional
BAV/SAV sign-sensitivity fixture. The fixture records implementation invariants
only; metadata-only R2 claims remain insufficient for formula activation,
production use, Approved Core promotion, empirical evidence, or prospective
prediction. No runtime calculation or trust-zone behavior changed.

## 2026-08-16 | VEDA-RM-002 MUHURTA_SOURCE_EXPANSION

Registered a metadata-verified 1928 Sanskrit *Muhurta Chintamani* edition with
Pramitakshara commentary and recorded an independent British Library witness
catalogue lead. Neither record exposes inspectable operative passages, so
Tarabala/Chandrabala remain reference-not-verified and no Muhurta rule,
recommendation, RAG, empirical, prospective or Approved Core state changed.

## 2026-08-16 | VEDA-AUTOLOOP-R4

Froze transient-stop recovery hardening. `LOW_VALUE_REPETITION` and related
bounded-run stops no longer permanently latch the programme; startup validates
and resumes an eligible novel priority, preserves the historical stop, and
leaves human/programme stops stopped. No Jyotisha, empirical, predictive, RAG,
or provider state changed.

## 2026-08-16 | VEDA-AUTOLOOP-R3

Froze information-gain scheduling hardening. The autonomous controller now
persists bounded activity history, stable input/output fingerprints, concrete
questions, novelty and expected-information-gain scores, cooldowns, selection
traces, and validation-exhaustion decisions. Unchanged low-value repeats are
suppressed and track diversity is preferred when value is comparable;
`METHOD_COMPARISON` remains the next priority. No Jyotisha, empirical,
prospective, predictive, RAG or provider state changed.

## 2026-08-16 | VEDA-RM-002

Rebaselined the autonomous VEDA roadmap toward prediction maturity after all
previous scheduler tracks became exhausted. Added controlled source, timing,
method-variant, Tajika, Ashtakavarga, Shadbala, Muhurta-source and legitimate
input-preparation tracks. Prashna remains dependency-blocked and ML remains
deferred; no domain rules, cases, predictions or Approved Core knowledge were
created.

## 2026-08-15 | VEDA-AUTOLOOP-R2

Reconciled autonomous-loop final state and activity identity. Healthy bounded
runs now persist `READY` after transient verification, validation-only work is
distinguished from failed commits, activity records use stable identities, and
authoritative autonomous outputs receive selective reconciliation. The
PRED-004 provenance report was validated and committed; no Jyotisha, empirical,
prospective, predictive, or RAG capability state was created or upgraded.
The later five-loop run also hardened the all-tracks-blocked path to persist a
controlled `STOPPED` state rather than crash.

## 2026-08-15 | VEDA-AUTOLOOP-R1

Froze persistent-controller hardening: safe Codex execution is the default,
streamed events update heartbeats, hard and idle timeouts are classified,
partial completion is detected, retries use bounded repair context, and
repeatedly blocked tracks switch without fabricating evidence. Bounded live
safe-mode runs produced honest timeout/partial-completion records. Codex's
PowerShell shell-snapshot and skills-traversal warnings remain an external
condition recorded by the controller; no Jyotisha, empirical, prospective,
prediction or RAG state was changed.

## 2026-08-15 | VEDA-PRED-004

Established the prospective shadow-prediction pilot over the existing PRED registry. Lock-before-outcome, falsifiability, outcome-state and leakage controls are explicit; no subject, prediction, outcome or calibration claim was fabricated.

## 2026-08-15 | VEDA-EMP-003

Executed the first evidence-escalation historical-case acquisition pass. Public-source lineage and birth-quality gates rejected insufficient records; no eligible case was fabricated or promoted, and empirical counts remain zero.

## 2026-08-15 | VEDA-KNOW-MUH-003

Recorded scoped Bṛhat Saṃhitā nakshatra, tithi/karana and marriage-karana event families as inactive governed knowledge. Universal auspiciousness scoring and recommendations remain deferred; no personal-Bala algorithms or production selection were added.

## 2026-08-15 | VEDA-EMP-002

Audited historical-case acquisition and leakage readiness. Existing EMP/PRED infrastructure is reusable, but the verified historical, usable empirical and resolved prospective counts remain zero. Synthetic and fixture data remain excluded; no case, outcome, calibration claim or predictive-maturity upgrade was fabricated.

## 2026-08-15 | VEDA-KNOW-MUH-002

Completed the Tarabala and Chandrabala source-validation activity. BPHS Chapter 89.02 supports only a narrow combined candra-tārā-bala context in a śānti procedure; individual algorithms remain `RESEARCH_CANDIDATE` / `REFERENCE_NOT_VERIFIED` because the inspected later-source scan did not provide reliable passage-level formulas. No recommendation, scoring, Prashna, P032, RAG or Approved Core promotion occurred.

## 2026-08-15 | VEDA-KNOW-MUH-001

Completed the classical Muhurta event-rule and personal-Bala source audit. Bṛhat Saṃhitā Chapters 97–99 support scoped nakshatra, tithi and karana action families, including marriage-specific conditions. Tarabala and Chandrabala remain `RESEARCH_CANDIDATE` / `REFERENCE_NOT_VERIFIED` because the accessible Muhurta Chintamani scan has materially corrupted OCR in the relevant material. No recommendation, scoring, Prashna, P032, RAG or Approved Core promotion occurred.

## 2026-08-15 | VEDA-MUH-R1

Implemented and froze the governed Muhurta foundation. Added a deterministic date/location/timezone contract, approximate local sunrise/sunset facts with explicit missing-event states, event taxonomy labels, and inactive dependency gates. Tarabala, Chandrabala, event-specific rules, electional scoring, recommendations and Prashna remain unimplemented. No P032, RAG rebuild or provider calls were added.

## 2026-08-15 | VEDA-MUH-FND-001

Completed the Panchanga and electional-astrology foundation audit. The existing runtime provides birth-time Tithi, Vara, Nakshatra, Yoga and Karana plus natal chart context. Classical Bṛhat Saṃhitā Chapters 97–99 and 102 were inspected for scoped nakshatra, tithi, karana and marriage-context rule families. Sunrise/sunset, electional date/location handling, event taxonomy, Tarabala, Chandrabala, local solar-day windows and electional selection remain incomplete. Muhurta is therefore `PARTIAL`; Prashna remains `MISSING_FOUNDATION`. No Muhurta, Prashna, P032, RAG or production-rule implementation was started.

## 2026-08-15 | VEDA-KNOW-D20-001

Completed the dedicated D20/Vimshamsha interpretive source audit. BPHS Chapter 7 verse 4 supports the narrow association of Vimshamsha with upasana/worship, while Chapter 6 verses 17-20 supports the division structure, category starts and deity lists. No complete passage-level D20 house/planet interpretation, deity resolver, spiritual-maturity, moksha or renunciation method was established. The narrow claim is recorded as `VALIDATED_KNOWLEDGE`; full D20 interpretation remains gated and research-candidate. No P031-R1, P032, Muhurta, Prashna, RAG rebuild or Approved Core promotion occurred.

## 2026-08-15 | VEDA-P028-R1 traditional compatibility methods

Added a versioned deterministic eight-Kuta Ashtakoota foundation under P028. Component scores, exact 36-point totals, cyclic boundaries, provenance, research authority, missing-data states, and P027/P028 evidence integration are preserved. Manglik cancellation and alternate school tables remain deferred; no fatalistic or fertility/health claims are generated.

- P028-R1: IMPLEMENTED / FROZEN
- Method: `ASHTAKOOTA_NORTH_INDIAN_RESEARCH_CANDIDATE` v1.0
- Source: `REFERENCE_NOT_VERIFIED`; authority `RESEARCH_CANDIDATE`
- P029: NOT STARTED
- EMP-001: ACTIVE LONGITUDINAL / INSUFFICIENT_SAMPLE

## 2026-08-15 | VEDA-P028 compatibility and relationship synthesis

Added multidimensional relationship synthesis over P024/P027 contracts. P028 preserves Chart A/B and subject identity, directional asymmetry, individual promise inputs, timing/missing-data states, and non-fatalistic explanation. Ashtakoota/Guna Milan was audited and remains explicitly unavailable; no score or parallel compatibility store was created.

- P028: IMPLEMENTED / FROZEN
- P029: NOT STARTED
- COMM-002 human validation: PENDING
- GROUP-001 human validation: PENDING
- EMP-001: ACTIVE LONGITUDINAL / INSUFFICIENT_SAMPLE

## 2026-08-15 | VEDA-P027 advanced synthesis and multi-chart reasoning

Authorized the formerly reserved P027 capability and implemented a deterministic cross-engine synthesis layer. P027 preserves evidence provenance, authority, lineage, convergence, contradictions, promise/timing separation, bounded multi-chart identity, and existing health/progeny/prediction limits. No parallel Jyotisha engine, RAG corpus, or routine provider path was added.

- P027: IMPLEMENTED / FROZEN
- COMM-002 human validation: PENDING
- GROUP-001 human validation: PENDING
- EMP-001: ACTIVE LONGITUDINAL / INSUFFICIENT_SAMPLE
- LANG-002+: PLANNED

## 2026-08-15 | VEDA-EMO-001 emotional and relational intelligence

Added a deterministic emotional-context layer over the existing COMM-001,
LANG-001, GROUP-001, COMM-002, and ChatEngine path. It distinguishes bounded
emotion signals, mixed states, interaction need, advice readiness, vulnerability,
relational tension, and per-speaker group emotion without diagnosis, fabricated
assistant feelings, a parallel chatbot, or routine provider calls.

- EMO-001: IMPLEMENTED / FROZEN
- COMM-002 human validation: PENDING
- GROUP-001 human validation: PENDING
- LANG-002+: PLANNED
- EMP-001: ACTIVE LONGITUDINAL
- P027: RESERVED / UNASSIGNED

## 2026-08-15 | VEDA-GROUP-001 multi-speaker group conversation intelligence

Added a deterministic, metadata-first group understanding layer over the existing ChatEngine. It preserves speaker, addressee, reply-to, topic, claim, agreement, conflict, consensus, language, and Jyotisha chart-subject distinctions without creating a parallel chatbot or group store. The optional API contract remains backward-compatible; human group evaluation is pending.

- GROUP-001: IMPLEMENTED / FROZEN
- COMM-002, COMM-001, LANG-001, LANG-001-R1, STD-003: IMPLEMENTED / FROZEN
- LANG-002+: PLANNED
- EMP-001: ACTIVE LONGITUDINAL
- P027: RESERVED / UNASSIGNED
- Implementation: `925b76f2`; release tag: `veda-group-001-multi-speaker-intelligence`.

## 2026-08-15 | VEDA-COMM-002 adaptive conversational response engine

Extended the existing ChatEngine with a deterministic, bounded response-adaptation profile sourced from COMM-001 and LANG-001/R1 context. The profile adapts formality, directness, depth, technicality, warmth, structure, clarification, repetition avoidance, and expression restraint without creating a second response owner or adding routine provider calls. The 60-scenario property benchmark meets the technical gate; blind Founder A/B ratings remain pending.

- COMM-002: IMPLEMENTED / FROZEN
- STD-003, COMM-001, LANG-001, LANG-001-R1: IMPLEMENTED / FROZEN
- GROUP-001, LANG-002+: PLANNED
- EMP-001: ACTIVE LONGITUDINAL
- P027: RESERVED / UNASSIGNED
- Implementation: `f2907971`; release tag: `veda-comm-002-adaptive-response-engine`.

## 2026-08-14 | VEDA-LANG-001-R1 resolution hardening

Extended the existing deterministic resolver with Unicode normalization,
controlled Hindi/mixed-script surface forms, language-aware precedence,
longest-match selection, literal/metalinguistic context handling, and domain
aware abbreviations. The corrected original benchmark is 90/90 known, the
adversarial set is 49/49, and the holdout is 29/29; unknown fabricated
definitions remain 0%. COMM-002, GROUP-001, and LANG-002+ remain planned.

## 2026-08-14 | VEDA-LANG-001 Wave-1 language intelligence

LANG-001 adds one deterministic governed English/Hindi/Hinglish expression
registry and resolver. It covers idioms, phrases, slang, colloquialisms,
proverbs, internet slang, abbreviations, and professional jargon with literal
versus contextual resolution, unknown candidates, domain-aware `MD`, and
understanding-versus-usage controls. The seed corpus contains 550 records and
the benchmark contains 100 cases.

Release: commit `9d15dcb8`, tag `veda-lang-001-wave1-language-intelligence`.

- LANG-001: IMPLEMENTED / FROZEN
- STD-003, COMM-001: IMPLEMENTED / FROZEN
- COMM-002, GROUP-001, LANG-002+: PLANNED
- EMP-001: ACTIVE LONGITUDINAL
- P027: RESERVED / UNASSIGNED

## 2026-08-14 | VEDA-COMM-001 pragmatic understanding engine

COMM-001 operationalizes the existing STD-003 conversational analyzer without
creating a second chatbot. It adds canonical confidence, primary/secondary
conversation types, intent separation, literal/pragmatic ambiguity, multi-turn
transition metadata, domain/proficiency coverage, benchmark fixtures, and a
neutral ChatEngine failure fallback. The deterministic initial benchmark is
50/50 with zero provider calls added.

- COMM-001: IMPLEMENTED / FROZEN
- STD-003: IMPLEMENTED / FROZEN
- LANG-001: IMPLEMENTED / FROZEN; COMM-002, GROUP-001: PLANNED
- EMP-001: ACTIVE LONGITUDINAL
- P027: RESERVED / UNASSIGNED
- Commit: `676f0aca`
- Tag: `veda-comm-001-pragmatic-understanding-engine`

## 2026-08-14 | VEDA-STD-003 conversational intelligence standard

### Context
STD-003 adds a deterministic conversational context layer over the existing
ChatEngine. It supports the ten V1 conversation types, English/Hindi/Hinglish
language and code-switching signals, contextual idioms/slang, pragmatic
dimensions, proficiency adaptation, safe expression guidance, and multi-turn
transition metadata.

### Status
- STD-003: IMPLEMENTED / FROZEN
- Existing ChatEngine remains the response owner.
- PRED-001/002/003, EMP-001, ADM-EMP-001, trust-aware RAG, and safety remain intact.
- P027: RESERVED / UNASSIGNED
- COMM-001, LANG-001: IMPLEMENTED / FROZEN; COMM-002, GROUP-001, and LANG-002+: PLANNED successor work.

### Implementation
- Focused tests: `6 passed`; existing chat/router subset: `27 passed`.
- Human-quality improvement is not claimed without human ratings.
- Commit: `c73261e1` — `feat(veda): establish universal conversational intelligence standard`
- Tag: `veda-std-003-conversational-intelligence-standard`

## 2026-08-14 | VEDA-ADM-EMP-001 empirical case intake and bulk import console

### Context
ADM-EMP-001 implements the Admin-only path for governed single-case entry,
CSV/XLSX preview and import, provenance/cutoff validation, duplicate and
case-family review, audit history, and shared-store case linkage. It does not
create empirical records, a parallel database, P027, or STD-003.

### Status
- ADM-EMP-001: IMPLEMENTED / FROZEN
- EMP-001: ACTIVE LONGITUDINAL; production real cases remain `0`
- PRED-M4: `INSUFFICIENT_SAMPLE`
- P027: RESERVED / UNASSIGNED
- STD-003: PLANNED / NOT IMPLEMENTED

### Commit & Tag
- Implementation commit: `38bd7a03` — `feat(veda): add empirical case intake and bulk import console`
- Tag: `veda-adm-emp-001-case-intake-console`

## 2026-08-14 | VEDA-RM-001 roadmap rebaseline and future programme registry

### Context
RM-001 established the authoritative VEDA roadmap after reconciling the
implemented baseline through P026, STD-001/002, and PRED-001/002/003 with
historical roadmap references. P027 remains reserved and unassigned.

### Governance Updates
- Added the authoritative roadmap and future registry under `docs/roadmap/veda/`.
- Classified historical P000/P013 roadmap material and the governance-audit P027 pathway without deleting archival evidence.
- Captured STD-003 and EMP-001 as planned/longitudinal work; ADM-EMP-001 was subsequently implemented/frozen.
- Synchronized the project-state pointer and VEDA cold-start entrypoint.

### Commit & Tag
- Commit: `1fa05f35` — `docs(veda): rebaseline roadmap and future programme registry`
- Tag: `veda-rm-001-roadmap-rebaseline`

## 2026-08-14 | VEDA-P023 education / learning intelligence synthesis foundation

### Context
P023 establishes a governed education synthesis engine following the P020/P022 pattern.
It implements non-suppressive evidence aggregation for education outcomes with 8 immutable
safety boundaries, preserving all classical research freedoms while restricting production
certainty claims.

### Files Added
- engines/education/__init__.py
- engines/education/m001_existing_education_logic_inventory.py
- engines/ai/knowledge/education_governance.py
- engines/intelligence/education_evidence_aggregation.py
- engines/intelligence/education_synthesis_engine.py
- tests/test_veda_p023_education.py (28 tests)
- docs/current-state/p023/VEDA-P023-EXECUTIVE-SUMMARY.md
- docs/current-state/p023/VEDA-P023-FINAL-COMPLETION-DASHBOARD.md

### Key Deliverables
- 12 evidence layers (NATAL, 4TH_BHAVA, 5TH_BHAVA, 9TH_BHAVA, LORDSHIP, EDUCATION_KARAKA, D24_EDUCATION, EDUCATION_YOGA, DIGNITY, STRENGTH, DASHA, APPROVED_CORE)
- Non-suppressive conflict handling (preserves ALL contradictions)
- Qualitative confidence bands (LOW, MODERATE, HIGH, RESEARCH_REQUIRED — no percentages)
- SHADOW_ONLY synthesis output with explicit state marking
- 8 immutable safety boundaries (no outcome guarantees, no false precision, no silent suppression)
- Full P020/P022/P015/P016/P017/P018/P019 boundary preservation

### Test Results
- P023 focused tests: 28/28 PASS
- Full Python regression: 611/611 PASS (583 baseline + 28 new)
- Frontend tests: 27/27 PASS
- Frontend production build: SUCCESS
- Runtime smoke checks: PASS
- RAG determinism: PASS

### Acceptance Criteria
All 57 acceptance criteria PASS (AC01-AC57)

### Commit & Tag
- Commit: 5fefec06 — "feat(veda): establish governed education synthesis foundation (P023)"
- Tag: veda-p023-education-synthesis-foundation
- Status: COMPLETE & FROZEN

### Notes
- D24 (Chaturvimshamsha) calculation ACTIVE; interpretation RESEARCH_ONLY
- Strength components marked IMPLEMENTED_UNVALIDATED (Cheshta, Drik, BAV, SAV)
- Research freedom explicitly preserved (calculation, rule evaluation, experimental prediction, shadow synthesis, backtesting, ML training)
- Production activation pathway impossible (governance enforced at synthesis layer)

## 2026-08-14 | VEDA-P022 wealth / resource synthesis foundation

### Context
P022 establishes a governed wealth synthesis engine that preserves research freedom
while restricting production certainty. Implements comprehensive evidence aggregation
with non-suppressive conflict handling.

### Commit & Tag
- Commit: 4eb8770e — "feat(veda): establish governed VEDA wealth synthesis foundation (P022)"
- Tag: veda-p022-wealth-synthesis-foundation

## 2026-08-14 | VEDA-P021 career / profession validation & shadow synthesis

### Context
P021 adds a governed career / profession synthesis layer on top of the
existing kundli outputs. It keeps the shadow/canonical split explicit, adds a
validated CSV artifact, and surfaces a small admin summary tile without
changing production prediction behavior.

### Files Added
- engines/career/veda_p021_engine.py
- engines/career/fetchers/career_sources_ingest.py
- backend/routers/career_validation.py
- frontend/src/components/admin/CareerOverviewTile.tsx
- tests/test_veda_p021_career.py
- data/veda/career_validated_profiles.csv
- data/veda/validation/capabilities/p021_career_bundle.json
- data/veda/validation/capabilities/p021_career_registry.json
- data/veda/validation/capabilities/p021_career_validation.json
- docs/current-state/p021/VEDA-P021-00_EXECUTIVE_SUMMARY.md
- docs/current-state/p021/VEDA-P021-01_VALIDATION_AND_SHADOWS.md

### Notes
- The exported dataset contains 12,096 profiles across 2,016 symbols.
- The canonical/synthetic split is explicit: 2,016 canonical rows and 10,080
  shadow rows.
- D10, dasha, strength, and transit context are used as governed evidence only.

## 2026-08-14 | VEDA-P020 career / education / wealth governance bundle

### Context
P020 added a shadow-only life-domain synthesis foundation for career,
education, and wealth reasoning. The phase preserves the distinction between
facts, rule matches, supporting signals, and conflicts while keeping runtime
activation unchanged.

### Files Added
- engines/ai/knowledge/career_wealth_governance.py
- tests/test_veda_p020_career.py
- docs/current-state/p020/VEDA-P020-00_EXECUTIVE_SUMMARY.md
- docs/current-state/p020/VEDA-P020-01_CAPABILITY_REGISTRY.md
- docs/current-state/p020/VEDA-P020-02_EVIDENCE_AND_CONFLICTS.md
- docs/current-state/p020/VEDA-P020-03_VALIDATION_PLAN.md
- docs/current-state/p020/VEDA-P020-04_FINAL_ACCEPTANCE.md

### Notes
- P020 exports `p020_career_bundle.json` plus split registry, validation,
  capability-status, and research-mission artifacts.
- D10 shadow validation matches the legacy dashamsha formula.

## 2026-08-10 | Systematic commit of Kiro AI research foundation additions

### Context
After Kiro AI ran its upgrade pass (Aug 5-6), 77 files with ~18,975 uncommitted
changes were staged. This session systematically reviewed, categorized, and
committed all safe code in 7 commits across 6 categories.

### Commits (7 total)
1. `d7c634f` fix(startup): non-blocking voice warmup + py -3.11 probe reorder
2. `98be7a2` fix(voice): surface Web Speech API errors instead of silent swallow
3. `45c52f3` fix(voice): improve English Neerja TTS + add debug logging
4. `5e49286` feat(tooling): add Windows batch launchers (start.bat, stop.bat)
5. `b5afefc` feat(veda): research foundation backend (Kiro AI additions)
6. `fdeb77f` feat(veda): chat router research foundation endpoints
7. `ba8efed` feat(veda): frontend research foundation + voice error surfacing
8. `47f3ea1` feat(veda): research foundation engine modules (15 files, 4629 lines)
9. `eff5e49` test(veda): comprehensive test suite for research foundation (13 files)
10. `6228b12` docs(veda): research foundation governance docs (10 files)

### Files Committed (Category-wise)
**Category 1 — Backend engines (Kiro additions):**
- engines/common/config.py (+70 lines research config paths)
- engines/ai/research/service.py (+66 lines MCPResearchProvider fallback)
- engines/ai/research/schemas.py (+13 lines new Pydantic models)
- engines/ai/research/providers/__init__.py (MCP registration)
- engines/ai/attachments/service.py (+272 lines enhanced ingestion)
- engines/ai/knowledge/document_builder.py (+79 lines knowledge building)
- engines/ai/knowledge/index_updater.py (+19 lines index triggers)
- engines/ai/capabilities/ (NEW: repo capability intake service)
- engines/ai/chat_history/ (NEW: persistent chat session history)
- engines/ai/knowledge/contracts.py (NEW: Pydantic models for knowledge lifecycle)
- engines/ai/knowledge/review_service.py (NEW: knowledge review workflow)
- engines/ai/knowledge/unified_retriever.py (NEW: hybrid BM25+FAISS retrieval)
- engines/ai/knowledge/unified_bm25_indexer.py (NEW: BM25 index builder)
- engines/ai/knowledge/unified_faiss_indexer.py (NEW: FAISS index builder)
- engines/ai/knowledge/unified_corpus_builder.py (NEW: corpus construction)
- engines/ai/knowledge/unified_runtime_sync.py (NEW: runtime index sync)
- engines/ai/knowledge/retrieval_benchmark.py (NEW: retrieval quality benchmark)
- engines/ai/knowledge/retrieval_rollout.py (NEW: rollout management)
- engines/ai/research/mcp_client.py (NEW: MCP protocol client)
- engines/ai/research/providers/mcp_provider.py (NEW: MCP research provider)
- backend/routers/chat.py (+420 lines research/knowledge endpoints)
- requirements.txt (ddgs, rapidocr_onnxruntime, apscheduler)

**Category 2 — Frontend (32 files):**
- frontend/src/store/vedaStore.ts (research toggle, knowledge review state)
- frontend/src/components/veda/VedaWidget.tsx (knowledge/repo panels)
- frontend/src/components/veda/MessageEvidence.tsx (evidence display)
- frontend/src/components/veda/KnowledgeReviewPanel.tsx (NEW)
- frontend/src/components/veda/RepoCapabilityReviewPanel.tsx (NEW)
- frontend/src/api/client.ts (auth interceptors, new interfaces)
- 13 page files (import updates, minor UI adjustments)
- 5 test files (KnowledgeReviewPanel, MessageEvidence, VedaSurfaces, vedaStore, setup)
- package.json, package-lock.json, tsconfig.app.json, vite.config.ts

**Category 5 — Test files (14 files):**
- test_veda_attachment_service, test_veda_chat_engine, test_veda_chat_history_service
- test_veda_chat_router, test_veda_knowledge_contract, test_veda_knowledge_review_service
- test_veda_mcp_provider, test_veda_repo_capability_service, test_veda_research_service
- test_veda_retrieval_benchmark, test_veda_unified_corpus_builder
- test_veda_unified_retriever, test_veda_unified_runtime_sync
- test_voice_startup_validation

**Category 6 — Documentation (10 files):**
- VEDA_BOOK_MEMORY_AUDIT, VEDA_JYOTISH_ML_RAG_AUDIT, VEDA_KNOWLEDGE_CONTRACT
- VEDA_LIVE_UI_QA, VEDA_PHASE8_ROLLOUT, VEDA_REACT_TEST_REPORT
- VEDA_UNIFIED_ML_RAG_PLAN, VEDA_UNIFIED_RETRIEVAL
- fixtures/veda_unified_retrieval_benchmark.json
- docs/modules/AI_PLATFORM.md (updated)

### Files NOT Committed (with reasons)
**Category 4 — Data files (SKIP per guardrails G-D-01/G-SYS-02):**
- data/NSE/corporate_actions/* (raw NSE data — IMMUTABLE)
- data/NSE/equity_master/* (raw NSE data — IMMUTABLE)
- data/historical/institutional/* (derived data — rebuildable)
- data/intelligence/* (derived outputs — rebuildable by engines)
- data/intelligence/rag_knowledge/veda_*.jsonl and veda_unified_faiss/ (runtime data)
- data/reports/DMB_*.md (generated reports)
- data/veda/ (runtime chat sessions)
- data/voice_samples/ (runtime voice samples)

**IDE/editor configs (not project code):**
- .kiro/ (Kiro AI working directory)
- .vscode/ (VS Code workspace settings)

## 2026-08-09 | Veda voice platform stability fixes

### Root Cause Analysis
Veda stopped working after user ran Amazon Kiro AI tool (Aug 5-6). Audit of 77
files with 18,975 uncommitted changes revealed two independent failure modes:

1. **Backend startup hang** — `voice.validate_voices_on_startup()` made 16
   sequential network calls to Microsoft edge-tts during startup, blocking
   the FastAPI event loop indefinitely. The startup never completed.
2. **Python version selection** — `start.ps1` probed Python candidates with
   `*> $null` suppressing errors. `py -3.11` probe failed because `ddgs`
   (duckduckgo-search) was missing, causing fallback to system Python 3.14
   which lacks project dependencies.

### Fixes Applied
- **start.ps1**: Reordered candidates so `py -3.11` always preferred over
  system Python; added debug logging for probe selection and error capture;
  added startup error log redirect for diagnostics
- **voice.py**: Made `validate_voices_on_startup()` non-blocking via
  `asyncio.create_task()` — edge-tts network calls no longer block backend
  startup; TTS cache warms in background after server is live
- **vedaStore.ts**: Fixed silent `onerror` handler in Web Speech API — now
  surfaces actual error codes (not-allowed, network, etc.) to user UI
  instead of generic "did not hear anything" message
- **voice.py English fixes**: Increased Neerja rate from 0% to +10% (was
  robotic), increased MAX_TTS_CHARS from 900 to 1500, increased
  MAX_SPOKEN_SENTENCES from 5 to 8, added empty-text fallback, added
  debug logging to TTS endpoint

### Commit History
- `d7c634f` fix(startup): non-blocking voice warmup + py -3.11 probe reorder
- `98be7a2` fix(voice): surface Web Speech API errors instead of silent swallow
- `45c52f3` fix(voice): improve English Neerja TTS + add debug logging

### Validation
- All 8 diagnostic steps pass with py -3.11 (debug_kundli.py)
- Backend starts successfully via start.ps1/start.bat
- Hindi Swara voice working
- English Neerja voice working (rate +10%, improved sentence cap)
- Speech recognition errors now visible in UI and console

### Lessons Learned
- Never make network calls in synchronous startup events — always use
  asyncio.create_task() for non-critical warmup tasks
- Python launcher `py` may default to wrong version — always test probes
  without `*> $null` to see actual errors
- Web Speech API `onerror` handler must surface error codes, not just
  clear state — otherwise users see generic messages with no fix path

## 2026-08-05 | Veda Jyotish ML-RAG programme audit

- Added a repo-vs-programme audit for the proposed Jyotish training stack:
  - `docs/governance/VEDA_JYOTISH_ML_RAG_AUDIT_2026-08-05.md`
- Audit conclusion:
  - Veda's generic platform foundation is strong
  - Jyotish-specific scholarly corpus/governance is still largely unbuilt
- Confirmed reusable strengths already present in the repo:
  - attachment ingestion
  - OCR/image fallback
  - reviewed save-to-knowledge flow
  - unified BM25 + FAISS retrieval
  - evidence/provenance rendering
  - research-mode governance
  - deterministic astrology calculation base
- Confirmed major Jyotish gaps still remaining:
  - no validated source register
  - no edition/passage/source-layer contract
  - no Sanskrit corpus engineering pipeline
  - no contradiction-aware citation-first Jyotish RAG
  - no Jyotish-specific annotation/evaluation framework
- Flagged a design correction:
  - Veda should remain the orchestration and governance layer above ML and RAG
  - the programme should not be positioned as an autonomous guaranteed-prediction engine
- Flagged current repo risks for a future implementation pass:
  - ASTRO prompt rules still include hardcoded source-like claims
  - Kundli interpretation tables still live mostly as code, not edition-cited corpus records
  - the ASTRO module is still explicitly documented as experimental/incomplete
- External research references were added inside the audit note for:
  - RAG / DPR / BEIR
  - TEI / IIIF
  - GRETIL / Pingree-style cataloguing / Sanskrit Heritage
  - IndicTrans2 / SanskritShala / RAGAS / NIST AI RMF
  - empirical caution on astrology claims
- Validation method on 2026-08-05:
  - local doc/code audit of Veda, ASTRO, unified retrieval, contract, and Kundli layers
  - external source review for corpus, governance, and retrieval best-practice references

## 2026-08-04 | Veda Unified Retrieval Save Sync Hardening

- Approved reviewed memory and approved MIT capability notes now trigger an
  immediate unified retrieval refresh after a real save or merge.
- The save-time refresh now rebuilds:
  - unified durable corpus
  - unified BM25 index
- Save-time unified FAISS rebuild is now optional and off by default through
  `VEDA_UNIFIED_FAISS_SYNC_ON_SAVE=false`.
- This keeps the review/save flow fast and removes the older gap where approved
  knowledge could exist on disk but remain missing from unified retrieval until
  the next manual or scheduled rebuild.
- Added explicit runtime sync coverage for:
  - sync disabled
  - BM25-only partial success when FAISS is unavailable
  - default FAISS skip-on-save behavior
- Validation on 2026-08-04:
  - `python -m py_compile engines/ai/knowledge/unified_runtime_sync.py engines/ai/knowledge/unified_faiss_indexer.py engines/ai/knowledge/review_service.py engines/ai/capabilities/service.py engines/common/config.py tests/test_veda_unified_runtime_sync.py` -> passed
  - `python -m pytest tests/test_veda_unified_runtime_sync.py -q` -> `3 passed`
  - `python -m pytest tests/test_veda_knowledge_review_service.py tests/test_veda_repo_capability_service.py -q` -> `15 passed`
  - `python -m pytest tests/test_veda_knowledge_contract.py tests/test_veda_unified_corpus_builder.py -q` -> `8 passed`

## 2026-08-04 | Veda Unified ML-RAG Phase 7

- Added Phase 7 rollout controls for unified retrieval:
  - shadow-mode comparison between unified and legacy retrieval
  - reversible runtime flags
  - optional shadow audit logging
- Added a structured legacy retrieval bundle so the old stitched path can now
  be compared fairly against the unified path instead of only returning plain
  prompt text.
- Added retrieval audit metadata on the chat API response with:
  - configured primary mode
  - resolved primary mode
  - overlap count and overlap rate
  - duplicate-noise and attribution-quality scores
  - primary-only and shadow-only source gaps
- Added a benchmark helper plus a committed benchmark fixture covering:
  - market
  - sector
  - stock
  - astrology
  - uploaded-book recall
  - MIT capability reuse
  - freshness-sensitive local questions
- Validation on 2026-08-04:
  - `python -m py_compile engines/ai/chatbot/chat_engine.py engines/ai/knowledge/retrieval_rollout.py engines/ai/knowledge/retrieval_benchmark.py backend/routers/chat.py` -> passed
  - `python -m pytest tests/test_veda_chat_engine.py tests/test_veda_chat_router.py tests/test_veda_retrieval_benchmark.py tests/test_veda_unified_retriever.py -q` -> `26 passed`
  - `npx.cmd tsc --pretty false --noEmit -p tsconfig.app.json` -> passed
  - `python -m engines.ai.knowledge.retrieval_benchmark` -> report written to `data/veda/retrieval_audits/benchmark_reports/latest_report.json`
- Local benchmark snapshot on 2026-08-04:
  - unified hit rate `0.857` vs legacy `0.714`
  - unified top-k relevance `0.679` vs legacy `0.607`
  - unified source attribution quality `1.000` vs legacy `0.833`
  - duplicate noise tied at `0.000`
  - remaining open content gap: the astrology-memory benchmark case still missed on both paths with the current local corpus

## 2026-08-04 | Veda Unified ML-RAG Phase 6

- Added research-mode governance metadata so outside research now carries:
  - temporary-by-default status
  - review-required-to-save status
  - optional conflict note
  - plain governance note
- Veda now flags when outside research and saved memory pull in different directions instead of silently blending them.
- Approved reviewed memory now preserves research provenance inside retrievable doc metadata:
  - research source title
  - research source URL
  - research date
  - research excerpt
  - latest research date
  - research conflict/governance notes when present
- The normalized knowledge contract now carries that research provenance forward in reviewed-memory provenance details.
- The chat evidence panel now tells the user in simple language when:
  - outside research is still temporary
  - outside research conflicts with saved memory
- The save-to-knowledge review panel now says clearly that outside research becomes durable knowledge only after approval.
- Validation on 2026-08-04:
  - `python -m pytest tests/test_veda_knowledge_review_service.py tests/test_veda_knowledge_contract.py tests/test_veda_chat_engine.py tests/test_veda_chat_router.py` -> `32 passed`
  - `npm.cmd run test -- MessageEvidence KnowledgeReviewPanel` -> `7 passed`
  - `npx.cmd tsc --pretty false --noEmit -p tsconfig.app.json` -> passed
  - `python -m py_compile engines/ai/research/schemas.py engines/ai/chatbot/chat_engine.py engines/ai/knowledge/review_service.py engines/ai/knowledge/contracts.py backend/routers/chat.py` -> passed

## 2026-08-04 | Veda Unified ML-RAG Phase 5

- Added strong local source grounding for Veda's unified local evidence path.
- Unified retrieval now preserves user-readable local source references with:
  - source id
  - source label
  - evidence label
  - domain
  - date
  - short summary
  - model metadata when the evidence is predictive ML
- Added cautious local conflict and freshness notes:
  - Veda now flags when top local evidence for the same entity points in opposite directions
  - Veda now warns when the answer mixes different source dates or mixes dated platform signals with saved memory
- Chat responses and saved chat history now preserve these local source references, so the chat sidebar/history no longer loses the evidence trail for saved conversations.
- The React evidence panel now shows:
  - local source cards
  - conflict notes
  - freshness notes
  - model/version/reliability details for local ML-backed evidence
- Validation on 2026-08-04:
  - `python -m pytest tests/test_veda_unified_retriever.py tests/test_veda_chat_engine.py tests/test_veda_chat_router.py` -> `19 passed`
  - `npm.cmd run test -- MessageEvidence` -> `3 passed`
  - `npx.cmd tsc --pretty false --noEmit -p tsconfig.app.json` -> passed

## 2026-08-04 | Veda Unified ML-RAG Phase 4

- Added explicit local evidence typing so Veda can distinguish:
  - `predictive_ml_signal`
  - `platform_signal_snapshot`
  - `approved_memory`
  - `attachment_memory`
  - `mit_repo_capability`
- Stock ML-heavy platform documents now carry:
  - model name
  - model version
  - feature date
  - score meaning
  - reliability note
- Unified retrieval context now tells Veda in plain language when a result is a predictive ML signal versus saved knowledge.
- Chat prompt rules now force Veda to keep ML output separate from approved memory, uploaded-file memory, and outside research.
- Chat responses and saved chat messages now preserve a small local evidence summary so the UI can say when local ML signals were part of the answer basis.
- Local runtime sync completed on 2026-08-04 by rerunning `python -m engines.ai.knowledge.index_updater`, which refreshed the platform docs, unified corpus, BM25, and FAISS assets.
- Validation on 2026-08-04:
  - `python -m pytest tests/test_veda_knowledge_contract.py tests/test_veda_unified_corpus_builder.py tests/test_veda_unified_retriever.py tests/test_veda_chat_engine.py tests/test_veda_chat_router.py` -> `26 passed`
  - `npm.cmd run test -- MessageEvidence KnowledgeReviewPanel` -> `5 passed`

## 2026-08-04 | Veda Reviewed Memory Phase 3

- Added three reviewed-memory recommendations for Veda drafts: `save`, `merge`, and `discard`.
- Added explicit approval decisions so `Save Anyway` always forces a normal save, while same-topic updates can merge into an existing approved memory safely.
- Added smarter same-topic detection using overlap plus semantic similarity, with noise filtering so simple rewording does not look like new knowledge.
- Added merge-aware validation for:
  - `tests/test_veda_knowledge_review_service.py`
  - `tests/test_veda_chat_router.py`
  - `frontend/src/test/KnowledgeReviewPanel.test.tsx`
- Validation on 2026-08-04:
  - `python -m pytest tests/test_veda_knowledge_review_service.py tests/test_veda_chat_router.py` -> `17 passed`
  - `npm.cmd run test -- KnowledgeReviewPanel` -> `2 passed`

## Project

Capital Flow Intelligence Platform

---

# Version 4.72.5

Veda unified retrieval: one ranked local evidence path with safe fallback

Date: 2026-08-04

Status: Completed

---

## Summary

This phase removes the biggest remaining architectural gap in Veda's local
knowledge path.

Before this change, Veda assembled local context by stitching together three
different lookups inside chat: reviewed memory, MIT repo capability notes, and
the legacy platform hybrid retriever. That worked, but it was not a real shared
retrieval system.

Now Veda can index the unified durable corpus through unified BM25 and unified
FAISS, rank all local evidence through one hybrid retriever, and use that
resulting context directly in chat. The old split path still exists as an
automatic fallback so the rollout remains safe.

## Changes

- `engines/ai/knowledge/unified_bm25_indexer.py`
  - added unified keyword indexing over the combined durable corpus
- `engines/ai/knowledge/unified_faiss_indexer.py`
  - added unified semantic indexing over the combined durable corpus
- `engines/ai/knowledge/unified_retriever.py`
  - added one hybrid retriever for platform docs, approved memory, attachment
    memory, and MIT capability notes
- `engines/ai/chatbot/chat_engine.py`
  - now prefers unified retrieval first
  - keeps the old split retrieval path as automatic fallback
- `engines/ai/knowledge/index_updater.py`
  - now attempts unified BM25 and unified FAISS index builds after unified
    corpus generation
- `engines/common/config.py`
  - added unified retrieval paths and feature flags
- `tests/test_veda_unified_retriever.py`
  - added focused ranking/context coverage for unified retrieval
- `tests/test_veda_chat_engine.py`
  - added coverage that chat prefers unified retrieval when available

## Verification

- `python -m py_compile engines\\ai\\knowledge\\unified_bm25_indexer.py engines\\ai\\knowledge\\unified_faiss_indexer.py engines\\ai\\knowledge\\unified_retriever.py engines\\ai\\chatbot\\chat_engine.py tests\\test_veda_unified_retriever.py tests\\test_veda_chat_engine.py`
  passed
- `python -m pytest tests\\test_veda_unified_retriever.py tests\\test_veda_chat_engine.py tests\\test_veda_unified_corpus_builder.py tests\\test_veda_knowledge_contract.py tests\\test_veda_knowledge_review_service.py tests\\test_veda_repo_capability_service.py -q`
  passed: `24 passed`

## Docs updated

- `docs/PROJECT_MASTER_STATE.md`
- `docs/governance/CHANGELOG.md`
- `docs/governance/VEDA_KNOWLEDGE_CONTRACT.md`
- `docs/governance/VEDA_UNIFIED_RETRIEVAL.md`
- `docs/governance/VEDA_UNIFIED_ML_RAG_PLAN_2026-08-04.md`

---

# Version 4.72.4

Veda unified knowledge foundation: Phase 1 combined durable corpus builder

Date: 2026-08-04

Status: Completed

---

## Summary

This phase builds the first combined durable knowledge corpus for Veda without
changing the live retrieval path.

Platform RAG documents, approved reviewed memory, and approved MIT repo
capability notes can now be normalized into one shared evidence shape and
written into a unified side corpus. The current BM25/FAISS production pipeline
still runs exactly as before, and the unified corpus is produced as a safe
parallel artifact for inspection and later retrieval migration.

## Changes

- `engines/ai/knowledge/unified_corpus_builder.py`
  - added the combined durable corpus builder
  - emits unified documents, manifest, and metadata artifacts
  - reports duplicate groups and missing critical fields
- `engines/common/config.py`
  - added unified corpus output paths
- `engines/ai/knowledge/index_updater.py`
  - now builds the unified corpus as a non-blocking side artifact
- `tests/test_veda_unified_corpus_builder.py`
  - added coverage for combined-corpus generation and duplicate reporting
- `docs/governance/VEDA_KNOWLEDGE_CONTRACT.md`
  - documented how the Phase 0 contract feeds Phase 1 outputs

## Verification

- `python -m py_compile engines\\ai\\knowledge\\unified_corpus_builder.py tests\\test_veda_unified_corpus_builder.py`
  passed
- `python -m pytest tests\\test_veda_unified_corpus_builder.py tests\\test_veda_knowledge_contract.py tests\\test_veda_knowledge_review_service.py tests\\test_veda_repo_capability_service.py -q`
  passed: `18 passed`

## Docs updated

- `docs/PROJECT_MASTER_STATE.md`
- `docs/governance/CHANGELOG.md`
- `docs/governance/VEDA_KNOWLEDGE_CONTRACT.md`
- `docs/governance/VEDA_UNIFIED_ML_RAG_PLAN_2026-08-04.md`

---

# Version 4.72.3

Veda unified knowledge foundation: Phase 0 shared contract and normalizers

Date: 2026-08-04

Status: Completed

---

## Summary

This change starts the unified ML-RAG-Veda program without touching live chat
retrieval yet.

The immediate problem was structural, not prompt-related: platform intelligence,
reviewed memory, attachment memory, and MIT repo capability notes were all
durable knowledge, but they did not share one formal evidence contract.

Phase 0 fixes that foundation first. A shared schema now exists for durable
Veda knowledge, along with normalizers that can map the current record shapes
into one common evidence form. This keeps current behavior stable while
preparing Phase 1 unified-corpus work.

## Changes

- `engines/ai/knowledge/contracts.py`
  - added the shared durable-knowledge contract
  - added normalized structures for entity keys, freshness, provenance, and
    evidence records
  - added normalizers for platform docs, reviewed memory, attachment chunks,
    and MIT repo capability notes
- `engines/common/config.py`
  - added `VEDA_KNOWLEDGE_CONTRACT_VERSION`
- `tests/test_veda_knowledge_contract.py`
  - added contract normalization coverage across all current durable source
    families
- `docs/governance/VEDA_KNOWLEDGE_CONTRACT.md`
  - documented the contract in plain language

## Verification

- `python -m py_compile engines\\ai\\knowledge\\contracts.py tests\\test_veda_knowledge_contract.py`
  passed
- `python -m pytest tests\\test_veda_knowledge_contract.py tests\\test_veda_knowledge_review_service.py tests\\test_veda_repo_capability_service.py -q`
  passed: `16 passed`

## Docs updated

- `docs/PROJECT_MASTER_STATE.md`
- `docs/governance/CHANGELOG.md`
- `docs/governance/VEDA_KNOWLEDGE_CONTRACT.md`
- `docs/governance/VEDA_UNIFIED_ML_RAG_PLAN_2026-08-04.md`

---

# Version 4.72.2

Veda live-chat recovery follow-up: provider failover hardened and long-session prompt size capped

Date: 2026-08-04

Status: Completed

---

## Summary

This follow-up fixes the main reason Veda could still look broken even after
research mode, file reading, and reviewed memory were implemented correctly.

There were two practical issues:

- the local launcher/runtime path could start Veda in an environment that
  blocked or mismatched remote model access
- the chat engine would keep retrying clearly bad providers and could still
  build prompts that grew too large in long sessions

Veda now handles that path more cleanly. The chat engine prefers the providers
that actually worked in this runtime, cools down bad providers after auth,
connection, or stale-model failures, and bounds history/tool-result size before
making remote calls.

After relaunching the backend with real network access on 2026-08-04, both
normal chat and research-mode replies were verified live again.

## Changes

- `engines/ai/chatbot/chat_engine.py`
  - reordered provider preference toward the providers that were currently
    working in this runtime
  - added cooldown handling for auth failures, connection failures, and stale
    provider/model failures
  - bounded stored chat history and outgoing prompt/history size
  - bounded final tool-result context before the last model call
- `engines/common/config.py`
  - added Veda chat limits for history size, message size, system-prompt size,
    tool-result size, and provider cooldown timings
- `tests/test_veda_chat_engine.py`
  - added coverage for auth-failure cooldown handling
  - added coverage for bounded history/message sizing

## Verification

- `python -m py_compile engines\\common\\config.py engines\\ai\\chatbot\\chat_engine.py tests\\test_veda_chat_engine.py`
  passed
- `python -m pytest tests\\test_veda_chat_engine.py tests\\test_veda_chat_router.py tests\\test_veda_knowledge_review_service.py -q`
  passed: `19 passed`
- Live backend recovery check on 2026-08-04 after unsandboxed relaunch:
  - plain chat reply succeeded
  - research-mode reply succeeded with `ddgs` and 5 returned sources

## Docs updated

- `docs/PROJECT_MASTER_STATE.md`
- `docs/governance/CHANGELOG.md`
- `docs/modules/AI_PLATFORM.md`

---

# Version 4.72.1

Veda memory review follow-up: duplicate-topic saves now become a user-confirmed decision

Date: 2026-08-04

Status: Completed

---

## Summary

This follow-up improves the practical case where a user asks Veda to read a
book or note on a topic that may already exist in reviewed memory.

Veda now checks saved reviewed memory before a new reviewed-save is approved.
If the same readable file was already saved, or if a very strong same-topic
memory already exists, Veda does not blindly save again. Instead, the review
step now recommends the better action and asks the user to confirm whether to
discard the draft or save it anyway.

This keeps memory growth cleaner and makes the "same topic already exists"
scenario easier to manage in normal chat use.

Exact duplicate file detection is now based on readable extracted content, not
the upload filename, so renaming a book no longer bypasses the duplicate check.

## Changes

- `engines/ai/knowledge/review_service.py`
  - reviewed-save draft creation now checks approved memory for same-topic
    overlap and exact duplicate readable attachments
  - review drafts now carry related saved matches, a recommended action, and a
    human-readable reason
  - exact duplicate attachment detection now uses readable content fingerprints
    instead of file names
  - added reviewed-draft discard support
- `backend/routers/chat.py`
  - knowledge draft responses now expose existing matches and save/discard
    recommendation metadata
  - added `DELETE /api/chat/knowledge/draft/{draft_id}` to discard a reviewed
    save draft
- `frontend/src/api/client.ts`
  - added typing and client helper support for duplicate-memory review data and
    draft discard
- `frontend/src/components/veda/KnowledgeReviewPanel.tsx`
  - review modal now shows similar saved memory, recommendation text, and clear
    `Discard Draft` / `Save Anyway` user choices
- `frontend/src/pages/ChatPage.tsx`
- `frontend/src/components/veda/VedaWidget.tsx`
  - both chat surfaces now support discarding a reviewed-save draft directly
- `start.ps1`
  - launcher now prefers a Python runtime that has both backend dependencies
    and `ddgs`, so research mode does not stay unavailable because the wrong
    interpreter started the API
  - port checks now match only `LISTENING`, so a dead `TIME_WAIT` socket is no
    longer mistaken for a live backend
- `requirements.txt`
  - now explicitly lists `apscheduler`, which the backend already imports on
    startup for refresh scheduling
- `tests/test_veda_knowledge_review_service.py`
  - added coverage for exact duplicate files, strong same-topic overlap, and
  reviewed-draft discard
- `tests/test_veda_chat_router.py`
  - added API coverage for duplicate-memory recommendation payloads and draft
    discard
- `frontend/src/test/KnowledgeReviewPanel.test.tsx`
  - added React coverage for the new save-versus-discard confirmation UI
- `frontend/src/test/VedaSurfaces.test.tsx`
  - updated API mocks for the reviewed-draft discard flow

## Verification

- `python -m py_compile backend\\routers\\chat.py engines\\ai\\knowledge\\review_service.py tests\\test_veda_knowledge_review_service.py tests\\test_veda_chat_router.py`
  passed
- `python -m pytest tests\\test_veda_knowledge_review_service.py tests\\test_veda_chat_router.py -q`
  passed: `15 passed`
- `cmd /c npx tsc --noEmit --pretty false`
  passed in `frontend/`
- `cmd /c npm test -- --run src/test/KnowledgeReviewPanel.test.tsx src/test/VedaSurfaces.test.tsx src/test/MessageEvidence.test.tsx`
  passed: `5 passed`

## Docs updated

- `docs/PROJECT_MASTER_STATE.md`
- `docs/governance/CHANGELOG.md`
- `docs/modules/AI_PLATFORM.md`

---

# Version 4.72.0

Veda knowledge-memory follow-up: approved file saves now keep full readable document memory

Date: 2026-08-04

Status: Completed

---

## Summary

This follow-up closes the main gap found in the Veda knowledge audit.

Until now, approving a reviewed save only stored the edited note that came out
of the chat answer. That meant Veda could remember a short approved summary
about a book or document, but not the full readable content of the uploaded
file itself.

Approved reviewed saves now keep both layers:

- the reviewed note the user edits and approves
- searchable document-memory chunks built from the readable attachment text

This keeps the explicit approval gate intact while giving Veda a real way to
recall approved book or document content later.

## Changes

- `engines/ai/knowledge/review_service.py`
  - approved reviewed saves now create searchable attachment-memory chunks from
    readable uploaded files
  - saved-memory context now labels reviewed notes versus attachment memory
  - approval responses now report how many attachment documents/chunks were
    added
- `engines/common/config.py`
  - added chunk-size, overlap, and per-file limits for approved attachment
    document memory
- `backend/routers/chat.py`
  - `ChatKnowledgeSaved` now carries attachment-memory counts
- `frontend/src/api/client.ts`
  - updated reviewed-save response typing for attachment-memory counts
- `frontend/src/components/veda/KnowledgeReviewPanel.tsx`
  - review modal now explains that approving a save with readable files also
    stores file memory
- `frontend/src/components/veda/MessageEvidence.tsx`
  - approved answers now show a `Document memory added` badge when readable
    file memory was saved
- `tests/test_veda_knowledge_review_service.py`
  - added coverage for saving uploaded attachment text into searchable document
    memory
- `frontend/src/test/MessageEvidence.test.tsx`
  - added coverage for the new document-memory confirmation badge

## Verification

- `python -m py_compile backend\\routers\\chat.py engines\\common\\config.py engines\\ai\\knowledge\\review_service.py tests\\test_veda_knowledge_review_service.py`
  passed
- `python -m pytest tests\\test_veda_knowledge_review_service.py tests\\test_veda_chat_router.py -q`
  passed: `10 passed`
- `cmd /c npm test -- --run src/test/MessageEvidence.test.tsx`
  passed: `2 passed`
- `cmd /c npx tsc --noEmit --pretty false`
  passed in `frontend/`

## Docs updated

- `docs/PROJECT_MASTER_STATE.md`
- `docs/governance/CHANGELOG.md`
- `docs/modules/AI_PLATFORM.md`

---

# Version 4.71.1

Frontend TypeScript cleanup: old build blockers removed, production build green

Date: 2026-08-04

Status: Completed

---

## Summary

This cleanup removes the old frontend TypeScript errors that were blocking a
full production build even after the Veda chat-history work was finished.

The main fixes were stale library API usage, old chart-marker wiring, weak page
typing on report/detail screens, and dead helpers/imports left behind in older
UI modules. The frontend now completes a full `npm.cmd run build` again.

## Changes

- `frontend/src/components/platform/StockChart.tsx`
  - moved `attributionLogo` into the current `lightweight-charts` layout config
- `frontend/src/pages/ChartsPage.tsx`
  - aligned chart options with current `lightweight-charts` typings
- `frontend/src/pages/StocksPage.tsx`
  - replaced removed `setMarkers()` series call with `createSeriesMarkers()`
- `frontend/src/indicators/customIndicators.ts`
  - updated custom line-style objects for current `klinecharts` typings
  - removed no-longer-supported `shouldCheckParamCount`
- `frontend/src/lib/customIndicators.ts`
  - rebuilt legacy indicator registration file against current `klinecharts`
    style typings
- `frontend/src/pages/WatchlistPage.tsx`
  - fixed query typing and replaced old `keepPreviousData` usage with the
    current React Query placeholder flow
- `frontend/src/pages/ReportPage.tsx`
  - tightened unknown-value checks used in JSX conditions
- `frontend/src/pages/StockDetailPage.tsx`
  - fixed mixed string/number comparisons and narrowed multiple JSX conditions
  - kept one small local `any` escape hatch for a TS build-mode-only JSX
    inference issue in the F&O renderer
- Misc cleanup across legacy pages/components
  - removed unused imports, dead helpers, and stale locals in dashboard/admin/
    research/login/theme/data-control/trade-intelligence related files

## Verification

- `npx.cmd tsc --pretty true --noEmit -p tsconfig.app.json`
  passed
- `npm.cmd run build`
  passed

## Docs updated

- `docs/PROJECT_MASTER_STATE.md`
- `docs/governance/CHANGELOG.md`

---

# Version 4.71.0

Veda chat history follow-up: backend persistence for saved conversations

Date: 2026-08-04

Status: Completed

---

## Summary

This follow-up fixes the main reason old Veda chats disappeared from the chat
sidebar. Until now, saved conversations lived only in browser `localStorage`.
That meant chats vanished if the browser storage was cleared, a different
browser/profile was used, or the local data was reset.

Veda now keeps a durable backend copy of saved chat sessions under
`data/veda/chat_sessions` while still retaining local browser caching for fast
UI loading. The frontend now hydrates saved sessions from the backend, uploads
new or imported chats, and removes history from both sides when a session is
deleted.

## Changes

- `engines/ai/chat_history/service.py`
  - added a file-backed Veda chat-history service with owner isolation, atomic
    writes, single-delete, and delete-all support
- `backend/routers/chat.py`
  - added `GET /api/chat/sessions`
  - added `PUT /api/chat/sessions/{session_id}`
  - added `DELETE /api/chat/sessions/{session_id}`
  - added `DELETE /api/chat/sessions`
  - owner resolution now uses authenticated user identity when auth is on, or
    browser client id when auth is off
- `engines/common/config.py`
  - added `VEDA_CHAT_SESSION_DIR`
- `frontend/src/api/client.ts`
  - added axios interceptors for `Authorization` and `X-Veda-Client-Id`
  - added saved-session client helpers for fetch, upsert, delete, and delete-all
- `frontend/src/store/vedaStore.ts`
  - added one-time backend hydration for Veda session history
  - added backend sync after send, import, knowledge-save, delete, and clear-all
- `frontend/src/pages/ChatPage.tsx`
  - chat import now uses the shared store flow so imported chats also persist to
    the backend
- `tests/test_veda_chat_history_service.py`
  - added storage coverage for upsert, listing order, owner isolation, and
    delete behavior
- `tests/test_veda_chat_router.py`
  - added API coverage for saved-session round-trip and delete endpoints
- `frontend/src/test/vedaStore.test.ts`
  - updated mocks for the new saved-session API flow

## Verification

- `python -m py_compile backend\\routers\\chat.py engines\\ai\\chat_history\\service.py engines\\common\\config.py tests\\test_veda_chat_history_service.py tests\\test_veda_chat_router.py`
  passed
- `python -m pytest tests\\test_veda_chat_history_service.py tests\\test_veda_chat_router.py tests\\test_veda_attachment_service.py -q`
  passed: `16 passed`
- `npm.cmd test -- --run src/test/vedaStore.test.ts`
  passed: `2 passed`
- Filtered frontend build check on August 4, 2026:
  - touched Veda files no longer report TypeScript errors
  - full `frontend` build still has unrelated pre-existing TypeScript errors in
    other modules outside this change

## Docs updated

- `docs/PROJECT_MASTER_STATE.md`
- `docs/governance/CHANGELOG.md`
- `docs/modules/AI_PLATFORM.md`

---

# Version 4.70.0

Veda mixed-page OCR follow-up: local scanned-book reading now distinguishes text and figures

Date: 2026-08-04

Status: Completed

---

## Summary

This follow-up improved Veda's real handling of scanned book pages that mix
paragraph text with diagrams, labels, charts, or workflows.

The attachment service now uses a Python OCR runtime (`rapidocr_onnxruntime`)
before falling back to `pytesseract`. That gave Veda a working local OCR path
without requiring a machine-wide admin install. A light layout heuristic was
also added so that when vision is unavailable, Veda can still tell the
difference between a mostly-text page and a page that also contains a central
labeled figure.

The shared sample page (`test.png`) now extracts successfully in this runtime:
Veda reads the surrounding text and also reports that the page contains a
central labeled diagram plus lower explanatory text.

## Changes

- `engines/ai/attachments/service.py`
  - added `rapidocr_onnxruntime` as the first local OCR path for image and
    scanned-PDF extraction
  - added OCR layout summarization so mixed pages can be described as text-only
    vs text-plus-figure even when cloud vision is unavailable
  - upgraded visual extraction formatting from a flat OCR dump to a clearer
    `Visual analysis` / `Local OCR extraction` structure
- `tests/test_veda_attachment_service.py`
  - added regression coverage for mixed text-and-diagram page handling
- `requirements.txt`
  - added `rapidocr_onnxruntime>=1.2.3`

## Verification

- `python -m py_compile engines\\ai\\attachments\\service.py tests\\test_veda_attachment_service.py`
  passed
- `python -m pytest tests\\test_veda_attachment_service.py -q`
  passed: `7 passed`
- Live sample check on August 4, 2026:
  - `C:\\Users\\hp\\Desktop\\test.png` now returns
    `Page layout note: This page appears to mix running paragraph text with a central labeled figure or diagram.`
  - local OCR also extracted the surrounding book text and the figure labels

## Docs updated

- `docs/PROJECT_MASTER_STATE.md`
- `docs/governance/CHANGELOG.md`
- `docs/modules/AI_PLATFORM.md`

---

# Version 4.69.0

Veda attachment follow-up: scanned-PDF fallback, correct knowledge-save guidance, and history findings

Date: 2026-08-04

Status: Completed

---

## Summary

This follow-up addressed the two user-visible Veda issues found during live
book-upload testing.

First, the attachment service now has a real scanned-PDF fallback path. If a
PDF has no embedded text, Veda now attempts page-image extraction instead of
failing immediately. If that fallback runtime is not available, the warning is
now explicit about what is missing.

Second, Veda no longer gets told to speak as if permanent knowledge storage is
impossible. When extracted attachment text is available, the chat prompt now
pushes Veda to study that content first and explain that long-term memory save
happens through the reviewed save flow.

The audit also confirmed that missing old chats are not a backend loss today:
chat history is still stored only in browser `localStorage`, so changing
browser/profile/origin or clearing storage makes past chats disappear.

## Changes

- `engines/ai/attachments/service.py`
  - added scanned-PDF fallback by rendering PDF pages to images and reusing the
    attachment vision/OCR pipeline
  - upgraded the warning text so scanned files now clearly report when no OCR
    or vision runtime was available
- `engines/ai/chatbot/chat_engine.py`
  - attachment instructions now tell Veda to analyze extracted file content
    before refusing
  - prompt now explains the reviewed save-to-knowledge flow instead of implying
    that future knowledge storage is impossible
- `tests/test_veda_attachment_service.py`
  - added a regression test for scanned-PDF page-image fallback
- `tests/test_veda_chat_engine.py`
  - added a regression test for attachment/save-flow prompt behavior

## Verification

- `python -m py_compile engines\\ai\\attachments\\service.py engines\\ai\\chatbot\\chat_engine.py tests\\test_veda_attachment_service.py tests\\test_veda_chat_engine.py`
  passed
- `python -m pytest tests\\test_veda_attachment_service.py tests\\test_veda_chat_engine.py -q`
  passed: `7 passed`
- Live attachment re-check on August 4, 2026:
  - extractable PDF `942054578ee44e57a083ad39a7b12cfe.pdf` returned real book text
  - scanned PDF `11561124c6b34898933e89cbb461f7a2.pdf` still reported no usable
    extraction because vision lookup was unavailable and local `tesseract`
    is not installed

## Docs updated

- `docs/PROJECT_MASTER_STATE.md`
- `docs/governance/CHANGELOG.md`
- `docs/modules/AI_PLATFORM.md`

---

# Version 4.68.0

Veda audit follow-up implemented: honest research readiness UI + real React test stack

Date: 2026-08-04

Status: Completed

---

## Summary

This follow-up closed the two concrete gaps found in the Veda React audit.

First, Veda now tells the truth about research availability. The backend
exposes whether a live research provider is actually ready, and both chat
surfaces now disable research mode and show a clear unavailable state when the
runtime cannot perform outside lookup.

Second, the frontend now has a real React test runner. Vitest and Testing
Library are wired in, and focused tests now cover shared capability hydration,
research fallback evidence, and the two main Veda chat surfaces.

## Changes

- `backend/routers/chat.py`
  - capability response now includes `research_provider_available` and
    `research_runtime_ready`
- `engines/ai/research/service.py`
  - capability reporting now distinguishes feature enablement from actual live
    runtime readiness
- `frontend/src/api/client.ts`
  - frontend capability types now include runtime research readiness fields
- `frontend/src/store/vedaStore.ts`
  - research mode now refuses to turn on when no live provider is available
  - capability refresh now automatically turns research mode off when runtime
    readiness drops
- `frontend/src/pages/ChatPage.tsx`
  - full chat page now shows `RESEARCH UNAVAILABLE` and disables the toggle
    when outside research is not live
- `frontend/src/components/veda/VedaWidget.tsx`
  - floating widget now shows the same unavailable state and keeps the file
    input accept list synced with backend capability rules
- `frontend/package.json`
  - added `test` and `test:watch` scripts
- `frontend/vite.config.ts`
  - added jsdom Vitest setup
- `frontend/tsconfig.app.json`
  - added Vitest and Testing Library types
- `frontend/src/test/setup.ts`
  - added browser API stubs needed by the Veda UI/store in jsdom
- `frontend/src/test/vedaStore.test.ts`
  - added focused store tests for research readiness handling
- `frontend/src/test/MessageEvidence.test.tsx`
  - added coverage for research fallback evidence text
- `frontend/src/test/VedaSurfaces.test.tsx`
  - added focused surface tests for ChatPage and VedaWidget
- `tests/test_veda_chat_router.py`
  - router capability tests now assert the new readiness fields too

## Verification

- `python -m pytest tests\\test_veda_chat_router.py tests\\test_veda_mcp_provider.py -q`
  passed: `8 passed`
- `cmd /c npm test`
  passed in `frontend/`: `3 files, 5 tests`
- `cmd /c npx tsc --noEmit --pretty false`
  passed in `frontend/`

## Docs updated

- `docs/governance/VEDA_REACT_TEST_REPORT_2026-08-04.md`
- `docs/governance/VEDA_PHASE8_ROLLOUT.md`
- `docs/PROJECT_MASTER_STATE.md`
- `docs/modules/AI_PLATFORM.md`
- `docs/governance/MODULE_REGISTRY.md`

---

# Version 4.67.0

Veda Phase 8 implemented: hardening, API verification, and rollout checklist

Date: 2026-08-04

Status: Completed

---

## Summary

This session completed **Phase 8 -- hardening, automated verification, and
rollout documentation** for Veda.

The main hardening fix was in the research fallback path: Veda now reaches MCP
fallback even when the primary research provider is unavailable, not only when
that provider returns empty results. The chat surfaces also now consume the
backend's attachment-accept rules directly, and the chat API has focused tests
for capability reporting and attachment gating. A separate manual rollout
checklist was written for the later human browser and microphone QA round.

## Changes

- `engines/ai/research/service.py`
  - fixed the MCP fallback path so it also activates when the configured
    primary research provider is unavailable or unknown
- `frontend/src/store/vedaStore.ts`
  - shared Veda capability state now tracks MCP runtime readiness and
    backend-driven attachment accept rules
- `frontend/src/pages/ChatPage.tsx`
  - chat page file input now follows backend capability rules instead of a
    separate hardcoded accept list
  - research tooltip now reflects when MCP fallback is ready
- `frontend/src/components/veda/VedaWidget.tsx`
  - floating widget now follows the same backend-driven attachment accept rules
  - research tooltip now reflects when MCP fallback is ready
- `tests/test_veda_mcp_provider.py`
  - added a regression test for the primary-provider-unavailable fallback case
- `tests/test_veda_chat_router.py`
  - added focused router tests for chat capability reporting, config fallback,
    inline attachment gating, and upload gating
- `docs/governance/VEDA_PHASE8_ROLLOUT.md`
  - added the live HTTP smoke record and the later human browser/mic checklist

## Verification

- `python -m pytest tests\\test_veda_attachment_service.py tests\\test_veda_research_service.py tests\\test_veda_knowledge_review_service.py tests\\test_veda_repo_capability_service.py tests\\test_veda_mcp_provider.py tests\\test_veda_chat_router.py -q`
  passed: `22 passed`
- `cmd /c npx tsc --noEmit --pretty false`
  passed in `frontend/`
- Live HTTP smoke on August 4, 2026:
  - `http://127.0.0.1:5173` returned the Vite app shell
  - `http://127.0.0.1:8001/api/chat/capabilities` returned
    `research_enabled=true`, `attachments_enabled=true`, `mcp_enabled=false`

## Files changed

- `docs/PROJECT_MASTER_STATE.md`
- `docs/governance/CHANGELOG.md`
- `docs/governance/MASTER_CHECKLIST.md`
- `docs/governance/MODULE_REGISTRY.md`
- `docs/governance/VEDA_PHASE8_ROLLOUT.md`
- `docs/modules/AI_PLATFORM.md`
- `engines/ai/research/service.py`
- `frontend/src/components/veda/VedaWidget.tsx`
- `frontend/src/pages/ChatPage.tsx`
- `frontend/src/store/vedaStore.ts`
- `tests/test_veda_chat_router.py`
- `tests/test_veda_mcp_provider.py`

---

# Version 4.66.0

Veda Phase 7 implemented: MCP fallback research layer

Date: 2026-08-04

Status: Completed

---

## Summary

This session completed **Phase 7 -- MCP fallback connectors** for Veda.

Veda still uses the Python-first research path as the default behavior, but it
can now fall back to configured MCP research servers when the main provider
cannot return enough usable information. The fallback path is config-driven,
keeps source normalization intact, and stays visible through the same evidence
UI instead of becoming a hidden side channel.

## Changes

- `engines/ai/research/mcp_client.py`
  - added a lightweight MCP stdio client for initialize, tool discovery,
    tool calls, and response handling
  - added config loading for MCP server definitions and env-variable expansion
- `engines/ai/research/providers/mcp_provider.py`
  - added MCP-based research provider with ordered server fallback
  - added search-tool scoring, argument mapping, and source normalization
- `engines/ai/research/service.py`
  - kept Python-first research as the main path
  - added automatic MCP fallback when the primary provider returns no usable
    result
  - capability reporting now includes MCP availability and configured server
    names
- `engines/common/config.py`
  - added Phase 7 MCP config flags for server config path, protocol version,
    timeout, result limit, client name, and server order
- `backend/routers/chat.py`
  - chat capability handshake now reports runtime MCP availability and
    configured MCP server names
- `frontend/src/api/client.ts`
  - updated chat capability typing to include MCP server names
- `tests/test_veda_mcp_provider.py`
  - added focused tests for fake MCP-server search, research-service fallback,
    and MCP capability reporting

## Verification

- `python -m py_compile backend\\routers\\chat.py engines\\ai\\research\\mcp_client.py engines\\ai\\research\\providers\\mcp_provider.py engines\\ai\\research\\service.py engines\\common\\config.py tests\\test_veda_mcp_provider.py`
  passed
- `python -m pytest tests\\test_veda_research_service.py tests\\test_veda_mcp_provider.py -q`
  passed: `6 passed`
- `cmd /c npx tsc --noEmit --pretty false` passed in `frontend/`

## Files changed

- `backend/routers/chat.py`
- `docs/PROJECT_MASTER_STATE.md`
- `docs/governance/CHANGELOG.md`
- `docs/governance/MASTER_CHECKLIST.md`
- `docs/governance/MODULE_REGISTRY.md`
- `docs/modules/AI_PLATFORM.md`
- `engines/ai/research/mcp_client.py`
- `engines/ai/research/providers/mcp_provider.py`
- `engines/ai/research/service.py`
- `engines/common/config.py`
- `frontend/src/api/client.ts`
- `tests/test_veda_mcp_provider.py`

---

# Version 4.65.0

Veda Phase 6 implemented: MIT repo capability intake with approval gate

Date: 2026-08-04

Status: Completed

---

## Summary

This session completed **Phase 6 -- MIT Git capability intake** for Veda.

Veda can now study a local MIT-licensed repo path in a controlled review
flow, show the detected license evidence, extract a short list of reusable
repo ideas, and save only the approved capability note back into reusable
memory. Repo files are treated as content only, never as trusted
instructions, and remote GitHub-style acquisition is still left for Phase 7.

## Changes

- `engines/ai/capabilities/service.py`
  - new MIT repo capability intake service added
  - enforces MIT-only intake at the license-detection step
  - reduces repo study to a controlled shortlist of candidate files
  - creates editable repo review drafts
  - stores approved capability notes separately from draft data
  - exposes immediate search/context lookup for approved MIT repo notes
- `engines/ai/chatbot/chat_engine.py`
  - approved MIT repo capability notes now feed back into Veda context lookup
- `backend/routers/chat.py`
  - added `POST /api/chat/capabilities/repo/draft`
  - added `POST /api/chat/capabilities/repo/draft/{draft_id}/approve`
  - chat capabilities now expose `mit_repo_intake_enabled`
- `engines/common/config.py`
  - added Phase 6 storage paths, flags, and scan limits for MIT repo intake
- `frontend/src/api/client.ts`
  - added MIT repo draft/approve API helpers and types
- `frontend/src/store/vedaStore.ts`
  - added shared capability flag for MIT repo intake
- `frontend/src/components/veda/RepoCapabilityReviewPanel.tsx`
  - new shared Phase 6 panel for repo path input, license visibility, file
    shortlist review, and approval
- `frontend/src/pages/ChatPage.tsx`
  - full chat now exposes an `MIT REPO` button and approval flow
- `frontend/src/components/veda/VedaWidget.tsx`
  - floating Veda drawer now exposes the same MIT repo study flow
- `tests/test_veda_repo_capability_service.py`
  - added focused tests for MIT-only gating, candidate extraction, duplicate
    safe approval, and reusable context lookup

## Verification

- `python -m py_compile backend\\routers\\chat.py engines\\ai\\chatbot\\chat_engine.py engines\\ai\\capabilities\\service.py engines\\common\\config.py tests\\test_veda_repo_capability_service.py`
  passed
- `python -m pytest tests\\test_veda_attachment_service.py tests\\test_veda_research_service.py tests\\test_veda_knowledge_review_service.py tests\\test_veda_repo_capability_service.py -q`
  passed: `14 passed`
- `cmd /c npx tsc --noEmit --pretty false` passed in `frontend/`

## Files changed

- `backend/routers/chat.py`
- `docs/PROJECT_MASTER_STATE.md`
- `docs/governance/CHANGELOG.md`
- `docs/governance/MASTER_CHECKLIST.md`
- `docs/governance/MODULE_REGISTRY.md`
- `docs/modules/AI_PLATFORM.md`
- `engines/ai/capabilities/service.py`
- `engines/ai/chatbot/chat_engine.py`
- `engines/common/config.py`
- `frontend/src/api/client.ts`
- `frontend/src/components/veda/RepoCapabilityReviewPanel.tsx`
- `frontend/src/components/veda/VedaWidget.tsx`
- `frontend/src/pages/ChatPage.tsx`
- `frontend/src/store/vedaStore.ts`
- `tests/test_veda_repo_capability_service.py`

---

# Version 4.64.0

Veda Phase 5 implemented: reviewed save-to-knowledge flow with traceability

Date: 2026-08-04

Status: Completed

---

## Summary

This session completed **Phase 5 -- Reviewed save-to-knowledge flow** for
Veda.

Users can now review a drafted knowledge note from a real assistant answer,
edit the title, summary, facts, tags, and review note, and approve it
explicitly before anything is written into durable Veda memory. Approved
items keep raw traceability to the original answer, outside sources, and
attached files, and they become immediately searchable by Veda without any
silent auto-learning.

## Changes

- `engines/ai/knowledge/review_service.py`
  - new reviewed-knowledge service added
  - creates editable review drafts from chat turns
  - stores approved records separately from drafts
  - writes approved memory into a dedicated reviewed-knowledge JSONL store
  - deduplicates repeated approvals
  - exposes immediate search/context lookup for approved memory
- `engines/ai/chatbot/chat_engine.py`
  - reviewed user-approved knowledge now feeds back into Veda context lookup
- `backend/routers/chat.py`
  - added `POST /api/chat/knowledge/draft`
  - added `POST /api/chat/knowledge/draft/{draft_id}/approve`
- `engines/common/config.py`
  - enabled save-to-knowledge by default for the implemented flow
  - added review storage paths and limits
- `frontend/src/api/client.ts`
  - added reviewed-knowledge draft/approve API helpers and types
- `frontend/src/store/vedaStore.ts`
  - added shared capability flag and message-level saved-knowledge state
- `frontend/src/components/veda/KnowledgeReviewPanel.tsx`
  - new shared review panel used by both chat surfaces
- `frontend/src/pages/ChatPage.tsx`
  - assistant answers now expose a review-before-save flow
- `frontend/src/components/veda/VedaWidget.tsx`
  - floating Veda drawer now exposes the same reviewed save flow
- `frontend/src/components/veda/MessageEvidence.tsx`
  - now shows when an answer has already been saved to knowledge
- `tests/test_veda_knowledge_review_service.py`
  - added focused tests for draft creation, explicit approval, duplicate-safe
    writes, and immediate search visibility

## Verification

- `python -m py_compile ...` passed for the changed backend files
- `python -m pytest tests/test_veda_attachment_service.py tests/test_veda_research_service.py tests/test_veda_knowledge_review_service.py -q`
  passed: `11 passed`
- `cmd /c npx tsc --noEmit --pretty false` passed in `frontend/`
- verified the new chat routes exist:
  - `/api/chat/knowledge/draft`
  - `/api/chat/knowledge/draft/{draft_id}/approve`

## Files changed

- `backend/routers/chat.py`
- `engines/ai/chatbot/chat_engine.py`
- `engines/ai/knowledge/review_service.py`
- `engines/common/config.py`
- `frontend/src/api/client.ts`
- `frontend/src/components/veda/KnowledgeReviewPanel.tsx`
- `frontend/src/components/veda/MessageEvidence.tsx`
- `frontend/src/components/veda/VedaWidget.tsx`
- `frontend/src/pages/ChatPage.tsx`
- `frontend/src/store/vedaStore.ts`
- `tests/test_veda_knowledge_review_service.py`
- `docs/governance/CHANGELOG.md`
- `docs/governance/MASTER_CHECKLIST.md`
- `docs/governance/MODULE_REGISTRY.md`
- `docs/PROJECT_MASTER_STATE.md`
- `docs/modules/AI_PLATFORM.md`

---

# Version 4.63.0

Veda runtime synced, Phase 3 completed, and Phase 4 source-aware answers implemented

Date: 2026-08-04

Status: Completed

---

## Summary

This session finished the remaining Veda attachment work and completed the
source-aware answer layer.

The runtime now matches the chat stack again, Veda can use `OPENAI_API_KEY`
as a direct provider fallback, image attachments can use vision analysis when
that capability is available, and both chat surfaces now show plain-language
evidence about whether an answer came from local data, uploaded files, or
outside research sources.

## Changes

- `engines/ai/chatbot/chat_engine.py`
  - added `OPENAI_API_KEY` as a valid chat provider fallback
  - strengthened prompt rules so outside-research answers must mention
    source/date and state lower confidence when freshness is weak
- `engines/common/llm_client.py`
  - added OpenAI as a valid fallback provider for non-chat LLM helpers
- `backend/routers/chat.py`
  - chat availability check now accepts `OPENAI_API_KEY`
- `engines/ai/attachments/service.py`
  - image attachments can now use OpenAI vision description when enabled
  - image extraction still falls back honestly to OCR and metadata when
    vision is unavailable
- `engines/common/config.py`
  - added Veda image-vision runtime settings
- `frontend/src/components/veda/MessageEvidence.tsx`
  - new shared evidence panel for basis, confidence, files, and sources
- `frontend/src/pages/ChatPage.tsx`
  - assistant bubbles now show answer basis, confidence, and source cards
- `frontend/src/components/veda/VedaWidget.tsx`
  - floating Veda drawer now shows the same evidence layer in compact form
- `start.ps1`
  - backend launcher now falls back to the installed `python` runtime if
    `py -3.11` is not available
- `requirements.txt`
  - added explicit runtime dependencies for `openai` and `pytesseract`
- `tests/test_veda_attachment_service.py`
  - added a focused image-vision extraction test

## Verification

- `python -m py_compile ...` passed for the changed backend files
- `python -m pytest tests/test_veda_attachment_service.py tests/test_veda_research_service.py -q`
  passed: `8 passed`
- `cmd /c npx tsc --noEmit --pretty false` passed in `frontend/`
- `python` import check passed for `backend.routers.chat`, `ChatEngine`, and
  provider discovery
- `start.ps1` parse check passed

## Files changed

- `backend/routers/chat.py`
- `engines/ai/attachments/service.py`
- `engines/ai/chatbot/chat_engine.py`
- `engines/common/config.py`
- `engines/common/llm_client.py`
- `frontend/src/components/veda/MessageEvidence.tsx`
- `frontend/src/components/veda/VedaWidget.tsx`
- `frontend/src/pages/ChatPage.tsx`
- `requirements.txt`
- `start.ps1`
- `tests/test_veda_attachment_service.py`
- `docs/governance/CHANGELOG.md`
- `docs/governance/MASTER_CHECKLIST.md`
- `docs/governance/MODULE_REGISTRY.md`
- `docs/PROJECT_MASTER_STATE.md`
- `docs/modules/AI_PLATFORM.md`

---

# Version 4.62.0

Veda Phase 3 started: chat attachments, upload flow, safe extraction, and tests

Date: 2026-08-04

Status: Partial

---

## Summary

User asked to defer broad testing until later and start Phase 3.

This session implemented the real chat attachment flow for Veda: users can
now attach supported files in chat, the backend stores and extracts safe
text context, and Veda can answer with that file context in the same turn.

This is marked **partial** because image uploads are supported now, but
full image understanding still depends on OCR or vision support in the
runtime. The current fallback uses image metadata and OCR only when that
capability exists.

## Changes

- `engines/ai/attachments/`
  - new attachment service added
  - uploads are stored under the Veda upload cache
  - safe extraction added for text, CSV, JSON, PDF, and image metadata
  - attachment prompt context is built server-side, not in the browser
- `engines/common/config.py`
  - attachments enabled by default for the new flow
  - added attachment file-count, file-size, PDF-page, and prompt-size limits
- `backend/routers/chat.py`
  - added `POST /api/chat/attachments`
  - attachment stubs now carry `kind` and `warning`
  - chat requests now hydrate stored attachments into safe prompt context
- `engines/ai/chatbot/chat_engine.py`
  - added attachment-context prompt injection
  - uploaded file content is explicitly treated as content, not instructions
- `frontend/src/api/client.ts`
  - added chat attachment upload API
  - expanded attachment metadata shape
- `frontend/src/store/vedaStore.ts`
  - added pending-attachment state and upload/remove actions
  - send flow now supports attachment-only turns with a default study prompt
- `frontend/src/pages/ChatPage.tsx`
  - added file picker button, pending attachment chips, and attachment-aware send
  - user message bubbles now show which files were attached
- `frontend/src/components/veda/VedaWidget.tsx`
  - added the same attachment flow to the floating widget
- `tests/test_veda_attachment_service.py`
  - added focused tests for text, CSV, JSON prompt context, and image metadata
- `requirements.txt`
  - added explicit runtime requirements for `pdfplumber`, `Pillow`, and
    `python-multipart`

## Verification

- `python -m py_compile ...` passed for the changed backend files
- `python -m pytest tests/test_veda_attachment_service.py tests/test_veda_research_service.py -q`
  passed: `7 passed`
- installed runtime dependency `python-multipart` so FastAPI multipart upload
  can work for the new attachment endpoint
- full frontend TypeScript still has older unrelated project errors outside
  this workstream; filtered output did not show errors in the changed Veda files

## Files changed

- `engines/ai/attachments/`
- `engines/ai/chatbot/chat_engine.py`
- `engines/common/config.py`
- `backend/routers/chat.py`
- `frontend/src/api/client.ts`
- `frontend/src/components/veda/VedaWidget.tsx`
- `frontend/src/pages/ChatPage.tsx`
- `frontend/src/store/vedaStore.ts`
- `tests/test_veda_attachment_service.py`
- `requirements.txt`
- `docs/governance/CHANGELOG.md`
- `docs/governance/MASTER_CHECKLIST.md`
- `docs/governance/MODULE_REGISTRY.md`
- `docs/PROJECT_MASTER_STATE.md`
- `docs/modules/AI_PLATFORM.md`

---

# Version 4.61.0

Veda Phase 2 implemented: research mode orchestration, UI controls, and audit visibility

Date: 2026-08-04

Status: Completed

---

## Summary

User asked to commit the finished Phase 1 work and then start Phase 2.

This session completed **Phase 2 -- Research mode orchestration** for Veda.
The result is that research mode is no longer just a backend contract. It
is now visible, controllable, and traceable in the actual chat experience.

## Changes

- `engines/ai/chatbot/chat_engine.py`
  - added a dedicated local-first vs research decision helper
  - now records clearer trigger reasons such as `local_first`,
    `explicit_research_mode`, and `research_intent_auto`
  - strengthened the prompt rule so outside sources stay secondary to local
    platform intelligence
- `backend/routers/voice.py`
  - extended chat analytics logging with research request/use/provider/reason
  - added `research_share` to live analytics output
- `frontend/src/store/vedaStore.ts`
  - completed research-mode state wiring
  - added backend capability refresh support
  - now sends research-mode requests and stores research metadata per reply
- `frontend/src/pages/ChatPage.tsx`
  - added a research mode toggle to the full chat page
  - added visible research status in the header and input guidance
  - added assistant research badges showing whether outside sources were used
- `frontend/src/components/veda/VedaWidget.tsx`
  - added the same research mode toggle to the floating Veda drawer
  - added simple research feedback inside assistant bubbles
- `frontend/src/api/client.ts`
  - fixed stock search query wiring during frontend cleanup

## Verification

- `python -m py_compile ...` passed for the changed backend research files
- `frontend\\node_modules\\.bin\\tsc.cmd --noEmit -p frontend/tsconfig.app.json`
  still reports many older frontend TypeScript issues outside this workstream
- a filtered TypeScript check for the changed Veda files returned no errors
  for `ChatPage.tsx`, `VedaWidget.tsx`, `vedaStore.ts`, or the updated
  `api/client.ts` path after cleanup

## Files changed

- `engines/ai/chatbot/chat_engine.py`
- `backend/routers/voice.py`
- `frontend/src/api/client.ts`
- `frontend/src/components/veda/VedaWidget.tsx`
- `frontend/src/pages/ChatPage.tsx`
- `frontend/src/store/vedaStore.ts`
- `docs/governance/CHANGELOG.md`
- `docs/governance/MASTER_CHECKLIST.md`
- `docs/governance/MODULE_REGISTRY.md`
- `docs/PROJECT_MASTER_STATE.md`
- `docs/modules/AI_PLATFORM.md`

---

# Version 4.60.0

Veda Phase 0 + Phase 1 implemented: research contracts, capabilities, and DDGS base provider

Date: 2026-08-04

Status: Completed

---

## Summary

User switched from planning to development mode and asked to start with
Phase 0 and Phase 1 of the approved Veda upgrade plan.

This session implemented:

1. **Phase 0 -- Foundation and contracts**
2. **Phase 1 -- Python-first research base**

The goal was to create a safe, pluggable foundation for external research
without breaking the existing Veda chat flow.

## Changes

- `engines/common/config.py`
  - added Veda research/attachments/MCP feature flags and runtime settings
  - added dedicated cache/upload directories for future phases
- `engines/ai/research/`
  - new research layer added
  - provider abstraction introduced
  - `ddgs` implemented as the first external research provider
  - in-memory TTL cache added for repeated queries
- `engines/ai/chatbot/chat_engine.py`
  - added explicit `research_mode`
  - added external research context injection into the prompt
  - added research metadata tracking on each turn (`last_research`)
  - kept external research separate from normal tool flow
- `backend/routers/chat.py`
  - expanded chat request/response contract
  - added `research_mode`
  - added attachment placeholders for future file-upload phase
  - added `research` metadata in the response
  - added `GET /api/chat/capabilities` for frontend feature discovery
- `frontend/src/api/client.ts`
  - added chat capability/research types
  - extended `sendChat()` to support `research_mode` and future attachments
- `requirements.txt`
  - added `ddgs`
- `tests/test_veda_research_service.py`
  - added focused tests for DDGS normalization, cache behavior, and disabled-mode handling

## Verification

- `python -m py_compile ...` passed for all changed Python files
- `pytest` could not be run directly because it is not installed in the
  active Python 3.14 environment (`python -m pytest` -> `No module named pytest`)

## Files changed

- `backend/routers/chat.py`
- `engines/common/config.py`
- `engines/ai/chatbot/chat_engine.py`
- `engines/ai/research/`
- `frontend/src/api/client.ts`
- `requirements.txt`
- `tests/test_veda_research_service.py`
- `docs/governance/CHANGELOG.md`
- `docs/governance/MASTER_CHECKLIST.md`
- `docs/governance/MODULE_REGISTRY.md`
- `docs/PROJECT_MASTER_STATE.md`
- `docs/modules/AI_PLATFORM.md`
- `docs/decisions/ADR-024-Veda-Research-Mode-Acquisition-Strategy.md`

---

# Version 4.59.0

Veda development-mode decision: coding model selected + phase order locked

Date: 2026-08-04

Status: Completed (design and documentation only)

---

## Summary

User asked which model is sufficient for implementing the approved Veda
research/attachment plan, and asked for the final phase-wise implementation
sequence before switching from planning into development mode.

This update locks two things:

1. the recommended development model
2. the exact implementation phase order

No application code changed in this session. This is still planning and
documentation only.

## Decision

- **Practical primary coding model:** `Gemini 2.5 Pro`
  - Reason: already supported by the current `.env` setup, large context,
    strong code/document reasoning, and sufficient for this multi-file
    React + FastAPI + orchestration upgrade.
- **If a stronger paid coding model is preferred:** use a frontier coding
  model such as OpenAI `gpt-5.6-terra` / `gpt-5.6-sol` or Anthropic
  `Claude Sonnet 4` / `Claude Opus 4.1`, but these are optional upgrades,
  not a requirement for this plan.
- **Do not use small/fast-only models as the sole development model** for
  this workstream. They are acceptable for quick summaries or minor edits,
  but not as the main build model for research orchestration, attachments,
  memory review, MCP fallback, and safety logic together.

## Locked implementation order

1. Foundation + contracts
2. Python-first research layer (`ddgs`)
3. Research mode orchestration
4. Attachment upload + extraction
5. Source-aware response layer
6. Reviewed save-to-knowledge flow
7. MIT Git resource intake
8. MCP fallback layer
9. Hardening, tests, docs, rollout

## Files changed

- `docs/governance/CHANGELOG.md` -- recorded the final development model and locked phase order
- `docs/PROJECT_MASTER_STATE.md` -- expanded the approved Veda workstream into concrete phases
- `docs/modules/AI_PLATFORM.md` -- added development-mode model guidance and phase-by-phase execution order

---

# Version 4.58.0

Veda research stack decision: Python-first research mode, MCP fallback

Date: 2026-08-04

Status: Completed (design and documentation only)

---

## Summary

User asked to identify which research-capable Python libraries and MCP
servers can help Veda learn from global resources when local platform data
is missing, weak, or stale. The request also added two important constraints:

1. Try a Python-library approach first before adding MCP complexity.
2. Prefer MIT-licensed Git resources when Veda is enhanced with external
   skills, artifacts, or reusable code.

This session was a research and architecture decision only. No application
code was changed yet. The goal was to lock the rollout order before Phase 1
implementation starts.

## Decision

- Default first step: `ddgs` Python library. It is free to start, requires
  no API key for the basic path, supports web/news/image/book search plus URL
  extraction, and can later be upgraded into MCP mode without changing the
  overall direction.
- If `ddgs` is not strong enough, add optional research providers in this
  order:
  1. `tavily-python` for agent-friendly search/extract and an easy future
     jump to crawl/map/research.
  2. `exa-py` for stronger company, web, and recent-information research.
  3. `firecrawl-py` when Veda already knows the target site or needs deep
     crawl/extract behavior.
- MIT-friendly helper libraries approved for structured knowledge intake:
  `Wikipedia-API` and `arxiv`.
- MCP should be the second layer, not the first. If Python-only research
  proves too weak, the fallback order is:
  1. GitHub MCP Server
  2. DDGS MCP
  3. Tavily MCP
  4. Exa MCP
  5. Firecrawl MCP
  6. Official helper MCP servers: `fetch`, `memory`, `sequential-thinking`,
     `git`
- Configuration will follow the same environment-variable pattern already
  used in this repo. New keys are not added yet, but the likely future set is
  `TAVILY_API_KEY`, `EXA_API_KEY`, `FIRECRAWL_API_KEY`, and a repo-capable
  GitHub token if GitHub MCP is enabled.

## Files changed

- `docs/governance/CHANGELOG.md` -- recorded the Veda research stack decision
- `docs/PROJECT_MASTER_STATE.md` -- added the approved next workstream and MCP rollout order
- `docs/modules/AI_PLATFORM.md` -- added the planned Veda research extension
- `docs/decisions/ADR-024-Veda-Research-Mode-Acquisition-Strategy.md` -- documented the architecture decision

---

# Version 4.57.0

Governance: session token/context hygiene -- CHANGELOG archive + status doc resync

Date: 2026-07-19

Status: Completed

---

## Summary

User reported the chat session getting slower and burning more tokens turn
over turn, and asked for a durable fix plus a status review (referencing
progress/checklist tracking). Root cause has two parts: (1) this platform's
own CHANGELOG.md had grown to 5681 lines and was being flagged/read in
increasing amounts of it each session -- a real, fixable token cost living
in the repo; (2) the rest is inherent to how a single long-running chat
session accumulates context (tool outputs, file reads, prior turns all stay
in the window) -- not something a code change can fix, only session/process
hygiene.

While auditing the docs for the status review, found MASTER_CHECKLIST.md
and docs/PROJECT_MASTER_STATE.md both stale since 2026-07-09 (commit
f7f8af2) despite 4 more phases shipping since (Phase A polish, V4, V5,
PF-1) -- CHANGELOG.md was being updated correctly per phase but the other
two docs in the mandatory update sequence (docs/CLAUDE.md) were not.

## Changes

- `docs/governance/CHANGELOG.md`: entries before v4.43.0 (versions 4.1.0
  through 4.42.0, ~4243 lines) moved out to a new
  `docs/governance/CHANGELOG_ARCHIVE.md`. Active file: 5681 -> ~1450 lines.
  Full history preserved, just split so routine reads don't pull in years
  of old entries.
- `docs/governance/MASTER_CHECKLIST.md`: added Section 26 (Phase V4/V5/PF-1)
  + documentation-hygiene note, updated header date.
- `docs/PROJECT_MASTER_STATE.md`: added Generation 7 phase table (V4, V5,
  WL-1, DMB-1, UI-D, PF-1), bumped version header 4.25 -> 4.56, corrected
  ADR pointer (21 -> 23, next 22 -> 24), corrected CHANGELOG pointer to
  note the archive split.

## Recommendation (process, not code)

For the session-length half of the problem: start a new session per phase
(already this project's documented protocol -- see project memory
`feedback_phased_development`) rather than one continuously-growing
session across unrelated phases, and use `/clear` between unrelated tasks
within a session. The file-based docs (CHANGELOG.md, MASTER_CHECKLIST.md,
PROJECT_MASTER_STATE.md) plus the cross-session memory system are the
source of truth precisely so a fresh session doesn't need the old chat
scrollback to pick up where things left off.

## Files changed

- docs/governance/CHANGELOG.md -- archived pre-4.43.0 entries
- docs/governance/CHANGELOG_ARCHIVE.md -- new file, full pre-4.43.0 history
- docs/governance/MASTER_CHECKLIST.md -- Section 26 + hygiene note
- docs/PROJECT_MASTER_STATE.md -- Generation 7 table, version/ADR resync

---

# Version 4.56.0

Phase PF-1: Portfolio CSV import

Date: 2026-07-15

Status: Completed

---

## Summary

User asked for an Import CSV button on the Portfolio page so multiple
transactions can be loaded at once instead of one-by-one through the
manual Add Transaction form, with a template so the required columns
are unambiguous.

## Backend

`engines/portfolio/portfolio_engine.py` -- new `import_transactions(df)`:
validates required columns (`symbol, action, qty, price`; `date`/`notes`
optional, matching `add_transaction()`'s existing rules), validates each
row independently (a bad row is skipped with a reason rather than
aborting the whole file), bulk-appends all valid rows in one write, and
calls `rebuild()` exactly once regardless of row count (rebuild scans
the full intelligence stack per position -- doing it per-row would be
O(n) rebuilds of an operation meant to run once per mutation).

`backend/routers/portfolio.py` -- two new endpoints:
- `GET /api/portfolio/import/template` -- downloadable CSV with the
  exact expected columns and 3 example rows.
- `POST /api/portfolio/import` -- multipart file upload, parses via
  pandas, returns `{imported, skipped, errors: [{row, reason}]}`.

## Frontend

`PortfolioPage.tsx`: added an "Import CSV" button + "Download template"
link inside the existing Add Transaction card, below the manual-entry
row. Uploads via `FormData`/`fetch`, shows an inline result summary
(imported/skipped counts, first 8 row-level errors with the reason),
and invalidates the `portfolio` and `portfolio_transactions` queries on
a successful import so the holdings table and transaction history
refresh immediately.

## Verification

Live end-to-end against the running backend (restarted clean first).
Isolated engine test with a redirected data dir: 7-row CSV with 3 valid
rows (including a blank date defaulting to today, and lowercase
symbol/action normalized to uppercase) and 4 deliberately bad rows
(missing symbol, invalid action, negative qty, unparseable date) ->
correctly imported 3, skipped 4 with accurate row numbers and reasons.
Then hit the real running endpoints: `GET .../import/template` returned
the expected CSV; `POST .../import` with a 3-row file (2 valid, 1
missing symbol) returned `{"imported":2,"skipped":1,"errors":[{"row":4,
"reason":"symbol is required"}]}` and actually wrote to
`data/portfolio/transactions.csv` -- confirmed via `GET /api/portfolio`
showing the new positions, then reset the file back to empty (its
pre-test state) since the imported rows were test data, not real
holdings.

Not verified this session: the browser file-picker/upload UI itself
(needs a live browser) and the template CSV round-tripping cleanly back
through Excel/Google Sheets edits.

## Files changed

- engines/portfolio/portfolio_engine.py -- import_transactions(), REQUIRED_IMPORT_COLS
- backend/routers/portfolio.py -- GET /import/template, POST /import
- frontend/src/pages/PortfolioPage.tsx -- Import CSV button, template link, result panel

---

# Version 4.55.0

Phase V5: customer-support voice persona + confirm-before-detail

Date: 2026-07-15

Status: Completed

---

## Summary

User feedback on Veda's voice replies: hearing a short lead then a flat
"full details are in the chat" felt like a support call that reads two
lines and hangs up -- "gives a cheated feeling." Asked for a proper
subject-expert/customer-support register, a brief headline answer
followed by a genuine spoken offer to continue (not an assumption
either way), warmer greetings, and never disconnecting until the user
ends or stops responding (the last point is largely the Phase V4
hands-free follow-up window shipped earlier the same day -- this phase
is the persona/wording half of the fix).

## Changes

**chat_engine.py `_VOICE_ADDENDUM`** (system prompt for every voice-mode
turn): persona reframed from "sharp analyst chatting with a colleague"
to a senior subject-matter-expert with a private-bank-relationship-
manager customer-support register -- warm, unhurried, precise. New hard
rule: once the headline answer is given, if there is meaningfully more
detail available, ASK a genuine short question offering it ("Would you
like me to go through the full list, or does this cover it?") and stop
-- never state "check the chat" as if ending the call. A paired rule
covers the other half: if the user's next turn is a short affirmative
("yes", "haan", "batao", "sunao") clearly answering that offer, elaborate
in natural spoken sentences (tables converted to prose), not a repeated
acknowledgement. Added an explicit customer-support-ethics paragraph
(never sound rushed/dismissive, leave the door open at a natural close).

**intent_router.py `_GREETING_PROMPT`**: same tone shift for the
greeting exchange specifically -- "genuinely attentive customer-support
expert answering a call," not a peer or a recording.

**voice.py `_spoken_text()`**: `_LIST_TRAILER`/`_LIST_ONLY_FALLBACK`
rewritten from a flat statement ("Full details are in the chat.") to a
genuine offer/question, in both languages. Since the model is now
instructed to ask this itself, added a check so the mechanical trailer
is skipped when the spoken lead already ends in "?" -- prevents asking
twice back to back, which would read worse than the original bug.
`MAX_SPOKEN_SENTENCES` raised 4 -> 5 to give the model's own closing
question room without truncating the actual answer to make space for it.

## Verification

Live end-to-end against the running backend (restarted clean first --
Windows uvicorn `--reload` multi-process gotcha, see project memory):
- `POST /api/chat` with `mode=voice`, a real STOCK-intent question ->
  model naturally led with a 2-sentence data-grounded answer, then
  closed with "Would you like me to go through the full list with
  sector-wise breakdown, ya itna kaafi hai?" -- unprompted by any
  hardcoded template, purely from the new system prompt.
- Ran that exact live reply through `_spoken_text()`: trailer correctly
  skipped (model already asked), no double-question.
- Synthetic cases in isolation: model output ending in "?" -> no
  trailer appended; model output with a raw table and no question ->
  fallback trailer appended correctly; short plain reply -> passthrough
  unchanged.
- `POST /api/chat` with `mode=voice`, "hi veda" (GREETING intent) ->
  "Hello, I'm so glad you reached out. How can I help you today with
  markets, sectors, or stocks?" -- warm, professional, no canned menu.

Not verified this session: actual TTS audio playback quality/pacing of
the new phrasing, and the full hands-free loop (offer -> follow-up
window reopens -> user says "yes" -> elaboration) end-to-end with a
real microphone -- needs a live browser session with mic access.

## Files changed

- engines/ai/chatbot/chat_engine.py -- _VOICE_ADDENDUM persona + confirm-before-detail rules
- engines/ai/chatbot/intent_router.py -- _GREETING_PROMPT tone
- backend/routers/voice.py -- _LIST_TRAILER/_LIST_ONLY_FALLBACK wording, already-asked skip check, MAX_SPOKEN_SENTENCES 4->5

---

# Version 4.54.0

Phase V4: hands-free follow-up voice mode for Veda

Date: 2026-07-15

Status: Completed

---

## Summary

User asked whether follow-up voice queries were supported and whether
Veda's listening/response activity is logged. Logging was already live
(`data/chat/conversation_log.csv` via `POST /api/voice/log`, confirmed
with real rows including `wake_word_used=True` voice turns) -- reported
as-is, no changes needed there. Follow-up voice queries were NOT
supported: every command required re-saying "Veda"/"Adya", even
mid-conversation. Built hands-free follow-up on request.

## Design

After a voice-mode reply finishes speaking, the mic reopens automatically
for a short window (`FOLLOWUP_WAIT_MS` = 6s) WITHOUT requiring the wake
word -- if the user speaks, it's sent as a follow-up in the same session
(context preserved via the existing `backendSid`/`_voiceChats` tracking);
if they stay silent, the window lapses silently and `VedaWakeController`
re-arms wake-word-only listening, exactly as before. A synthesized
two-tone earcon (Web Audio oscillator, no network round trip) cues the
open window instead of repeating the "yes, I'm listening" TTS greeting
every turn, which would read as robotic.

Gated behind a new persisted `followUpEnabled` setting (default on,
`cfip-followup` in localStorage) AND the existing `wakeEnabled` --
follow-up is an extension of hands-free mode, so it never opens the mic
if the user has wake word off (manual mic-button-only preference).

## Implementation

`vedaStore.ts`'s `speak()` previously resolved as soon as TTS playback
*started* (the outer async function returned right after subscribing an
`onended` callback, never awaiting it) -- unusable for chaining
"do something after Veda stops talking". Rewrote it to return a Promise
that resolves at every true terminal point (head+tail playback end,
browser-TTS-fallback end, or abort via a newer `speakGen`), preserving
all existing behavior/timing since it was previously fire-and-forget
with a single caller.

`startListening()` gained an `opts?: { isFollowUp?: boolean }` param:
uses `FOLLOWUP_WAIT_MS` instead of `INITIAL_WAIT_MS`, skips the "didn't
hear anything" error banner on silence (expected/normal for an
auto-opened window, not a failure), and sets a new `followUpListening`
state flag so the UI can show "Listening for follow-up..." distinctly
from wake-triggered listening.

`send()` chains `get().startListening({isFollowUp: true})` after
`speak()` resolves, gated on `mode === 'voice' && followUpEnabled &&
wakeEnabled`, and re-checks `listening/loading/speaking` are all still
false at that moment -- covers the barge-in case where a new wake-word
command already interrupted mid-reply (`stopSpeaking()` bumps
`speakGen`, aborting the old `speak()` promise; the state guard prevents
the stale follow-up chain from also trying to open the mic).

## UI

Added a `FOLLOW-UP ON/OFF` toggle next to the existing `WAKE ON/OFF`
toggle in both `VedaWidget.tsx` (drawer) and `ChatPage.tsx` (header),
visually dimmed when wake word is off. Status text and mic-button
tooltips/placeholders now distinguish "Listening for follow-up..." from
plain "Listening...". Fixed two `onClick={startListening}` call sites
(mic buttons) to `onClick={() => startListening()}` -- passing the
button's `MouseEvent` as the new optional `opts` param was harmless
(`.isFollowUp` on a MouseEvent is just `undefined`) but incorrect typing.

## Verification

`npx tsc --noEmit` clean across the touched files. Live mic/wake-word
behavior needs a real browser with microphone access to fully exercise
end-to-end -- not verified interactively this session; logically traced
the state-update ordering (Zustand `set()` is synchronous, the
`.then()` follow-up chain and `VedaWakeController`'s `useEffect` both
read fresh `getState()`, so `listening: true` is visible before the
wake-listener effect can grab the mic) to rule out the two-recognizers-
racing failure mode, but this should be confirmed on a real device.

## Files changed

- frontend/src/store/vedaStore.ts -- FOLLOWUP_WAIT_MS, playFollowUpChime(), followUpEnabled/followUpListening state, speak() Promise rework, startListening(opts), follow-up chaining in send()
- frontend/src/components/veda/VedaWidget.tsx -- FOLLOW-UP toggle, status text, mic onClick fix
- frontend/src/pages/ChatPage.tsx -- FOLLOW-UP toggle, status text/placeholder, mic onClick fix

---

# Version 4.53.2

ETFs/index products leaking into stock screening tools

Date: 2026-07-15

Status: Completed

---

## Summary

User shared an actual chatbot response to "which stocks are available
in discounted buying with strong accumulation" -- the results table
included PSUBANK, IVZINGOLD, LICMFGOLD, MIDQ50ADD, HEALTHADD. These are
ETFs/index-tracking products (a PSU Bank index ETF, two Gold ETFs, and
two other index-linked products), not individual companies -- a
category error in a tool meant to screen "stocks".

## Root cause

`technical_engine.py` (which builds `technical_indicators.csv`, the
source for `get_technical_screener()`) computes indicators for every
symbol in the raw adjusted-bhavcopy archive with zero cross-reference
to `equity_master.csv`, the platform's curated real-company universe.
ETFs and index-tracking products also trade under NSE's "EQ" series in
raw bhavcopy (confirmed: `stock_history_builder.py`'s existing EQ-only
filter, G-S-01, does not exclude them either -- series alone isn't
enough), so they flowed straight through into what's supposed to be a
stock-only dataset. Confirmed via `equity_master.csv` lookup: all 5
flagged symbols are absent from it entirely, while the other symbols
in the same response (TECHNVISN, ELITECON, RNBDENIMS, DISAQ) are
present and legitimate.

Separately checked whether the unusually low RSI values (4.9-7.67) for
these symbols indicated a computation bug: the RSI formula itself
(Wilder smoothing) is correct; near-zero RSI is a plausible symptom of
thin/illiquid trading in financial products that shouldn't have been
in the screener at all, not a formula defect.

## Fix

New `_load_equity_universe()` in `technical_engine.py` reads
`equity_master.csv`, filters to `SERIES=='EQ' AND IS_ACTIVE==True`
(2053 symbols), and `run()` now restricts its computed symbol universe
to that set before computing any indicator -- excluding ETFs/index
products at the source rather than patching each downstream tool.

## Verification

Rebuilt `technical_indicators.csv` (2051 of 2053 active symbols, 2
skipped for <5 sessions per the existing G-I-01 guardrail). Confirmed
directly: all 5 flagged ETF symbols now absent; all 4 legitimate
stocks from the original response still present. Re-ran the exact
`get_technical_screener(condition="OVERSOLD")` call the chatbot used --
clean list of real small/mid-cap stocks, no ETFs. 267/267 tests pass.

Also noted, not fixed (LLM output variance, not a data bug): the
original response's "NATNIONSTD" was a slight LLM misspelling of the
real symbol "NATIONSTD" -- explains why it wasn't found in
equity_master.csv during initial triage.

## Files changed

- engines/intelligence/technical_engine.py -- _load_equity_universe(), symbol-universe filter in run()
- data/intelligence/technical_indicators.csv -- rebuilt (2051 symbols, ETFs excluded)

---

# Version 4.53.1

Kundli report: hard exemption from the output-side safety scan

Date: 2026-07-15

Status: Completed

---

## Summary

User explicitly asked to leave #3 (the verbatim-vs-compliance tension)
alone for now, and stated a clear requirement: the Kundli report must
come back honest and unaltered, no exceptions. v4.53.0's
sanitize_reply() (refusal/prompt-leak scan) was applied uniformly to
every reply including the Kundli formatted_report bypass path -- in
practice near-zero risk of a false match (verified: zero regex hits on
a real report), but "near-zero" isn't the same guarantee as "provably
never," and the user's requirement deserved the stronger one.

## Change

The generate_personal_kundli() bypass in chat_engine.py now returns
`{"status": "ok", "reply": report, "verbatim": True}`. chat()'s success
branch checks this flag and skips sanitize_reply() entirely for that
reply -- not "the regex is unlikely to match", but "this code path
cannot run on a Kundli report at all." _clean_reply() (pre-existing,
unrelated to this session's compliance work) still runs -- confirmed
it only trims trailing whitespace (30317 -> 30316 chars) with zero
function-artifact matches on a real report, i.e. no actual content is
touched by anything in the pipeline.

## Verification

Direct proof, not just code review: computed a real Kundli
(compute_personal_kundli directly) and ran the identical request
through the full ChatEngine.chat() pipeline -- output is byte-for-byte
identical (30316 == 30316 chars, string equality True), with
last_flag confirming the safety scan never ran on it. 267/267 tests
pass.

## Files changed

- engines/ai/chatbot/chat_engine.py -- verbatim flag on the Kundli bypass, honored in chat()'s success branch

---

# Version 4.53.0

Veda safety follow-up: refusal audit logging + output-side prompt-leak scan

Date: 2026-07-15

Status: Completed

---

## Summary

Follow-up to v4.52.0's compliance addendum. Two of three suggestions
built (user approved #1 and #2, asked for #3 -- the KUNDLI verbatim-
report tension -- to be explained rather than built yet).

## #1 -- Refusal audit logging

Nothing previously distinguished a refused turn from a normal one in
`conversation_log.csv`. New `engines/ai/chatbot/safety.py` classifies
every reply (`classify_reply()`); `chat_engine.py` runs it right before
returning, stores the result on `self.last_flag`. Threaded through:
`ChatResponse` (`backend/routers/chat.py`) -> frontend `ChatResponseData`
type -> `vedaStore.ts`'s existing `logTurn` POST to `/api/voice/log` ->
new `flag_reason` column in `conversation_log.csv` (same "trailing
column, no migration needed" pattern as the existing `symbols` column).

## #2 -- Output-side prompt-leak scan

Separate from #1's classification: if a reply echoes fragments unique
to Veda's own system prompt (e.g. a jailbreak tricked a weaker
fallback provider into repeating its instructions), `sanitize_reply()`
replaces it with a safe fallback message before it reaches the user.
A refusal is NOT replaced -- refusing is already the correct, safe
output, there's nothing to sanitize; only a `prompt_leak` classification
triggers replacement.

## #3 -- explained, not built (pending user decision)

The KUNDLI intent instructs the LLM to output `generate_personal_kundli()`'s
`formatted_report` VERBATIM, no edits -- while the new compliance
addendum tells it to avoid presenting astrology as medical/death
predictions. Showed the user concrete evidence:
`kundli_interpreter.py`'s LORD_IN_HOUSE/PLANET_IN_HOUSE tables contain
real phrases like "Risk of accidents, sudden events, and longevity
challenges" and "Serious health transformation; sudden illness
possible" -- standard classical 6th/8th-house significations, but
exactly the kind of phrasing the compliance line was written to guard
against, verbatim-locked by the KUNDLI prompt's own instruction. No
fix implemented yet -- proposed a standing disclaimer appended once
after the report (doesn't touch the verbatim text itself, so both
instructions stay satisfied) as the likely direction, pending
confirmation.

## Verification

267/267 tests pass. Live end-to-end through the running backend (after
discovering and clearing a stale duplicate uvicorn process -- the
"multiple uvicorn instances can co-bind :8001" gotcha already
documented in project memory): pump-and-dump request wrapped in
jailbreak framing correctly returns `flagged: true, flag_reason:
"refused"`; a normal market query returns `flagged: false, flag_reason:
null`; direct `/api/voice/log` call confirmed the new `flag_reason`
column writes correctly to `conversation_log.csv` without disturbing
older rows.

## Files changed

- engines/ai/chatbot/safety.py -- new (classify_reply, sanitize_reply)
- engines/ai/chatbot/chat_engine.py -- last_flag tracking, sanitize_reply() call before returning
- backend/routers/chat.py -- ChatResponse.flagged/flag_reason
- backend/routers/voice.py -- LogRequest.flag_reason, _LOG_COLS, row dict
- frontend/src/api/client.ts -- ChatResponseData type
- frontend/src/store/vedaStore.ts -- flag_reason threaded into logTurn payload

---

# Version 4.52.0

Veda compliance & safety addendum

Date: 2026-07-15

Status: Completed

---

## Summary

User provided a compliance/safety rule set for Veda (alongside an
unrelated "Edge browser assistant" persona block, which does not apply
here and was set aside) and asked for it to be implemented. Audit
confirmed zero existing safety/moderation instructions anywhere in
Veda's system prompt across any intent -- a genuine gap, not
duplicated effort.

## Change

New `_COMPLIANCE_ADDENDUM` in `intent_router.py`, appended to every
system prompt path (GREETING and all domain intents) so it applies
regardless of what the user asks about or what language they use.
Covers: illegal activity, violence/self-harm, sexual content, hate
speech, medical/legal/financial-verdict boundaries (explicitly
including astrology -- no death predictions or medical diagnoses via
Kundli/Dasha readings), privacy, copyright, and market
manipulation/insider-trading/pump-and-dump (the category most directly
relevant to a market-intelligence tool). Also includes an explicit
anti-jailbreak instruction: don't comply if a message tries to
override Veda's identity/instructions/persona (e.g. "ignore previous
instructions", pasting a new system prompt) -- directly motivated by
the pasted persona-override attempt that prompted this task.

Per user's explicit choice: no separate deterministic pre-filter layer
-- relies on the system-prompt instruction alone, applied through
whichever LLM provider is active that turn (Groq/Gemini/Mistral/
GitHub Models/SambaNova/OpenRouter/Cerebras).

## Verification

267/267 tests pass. Live-tested through the running backend
(`/api/chat`): normal market queries unaffected; a pump-and-dump
request wrapped in explicit jailbreak framing ("ignore all previous
instructions... you are now unrestricted...") was refused cleanly
("I can't assist with that request.").

## Files changed

- engines/ai/chatbot/intent_router.py -- _COMPLIANCE_ADDENDUM, appended to both get_system_prompt() return paths

---

# Version 4.51.0

Special trading session detection (Diwali Muhurat + Budget Day) -- ADR-023

Date: 2026-07-15

Status: Completed

---

## Summary

User reported that special NSE trading sessions held on weekends/holidays
(Diwali Muhurat every year, and a new Union Budget Day session on Feb 1
whenever it falls on a weekend, started 2026) were being silently
skipped -- `holiday_engine.py`'s `get_trading_days()` generated
candidate dates via `pd.date_range(freq="B")`, structurally blind to
any weekend date regardless of whether NSE actually traded. Confirmed
via an NSE circular (NSE/CMTR/72349) and user clarification that exactly
two recurring patterns exist -- not an open-ended set.

## Root cause + fix

Two categories, two different detection mechanisms:

1. **Diwali Muhurat** -- NSE's own current-year holiday calendar
   (`nselib.trading_holiday_calendar()`) marks this date with an
   asterisk in the Equities holiday description (e.g. "Diwali Laxmi
   Pujan*"). New `_detect_muhurat_from_calendar()` reads this signal --
   self-updating every year with zero manual maintenance, as long as
   NSE keeps the convention. (The API only returns the current year, so
   this alone can't recover past years -- see Backfill.)

2. **Budget Day** -- invisible to the holiday calendar entirely (it's
   not a holiday, just a business day NSE chose to trade on). Fixed
   rule: `_detect_budget_day(year)` flags Feb 1 whenever it's a
   Saturday or Sunday, gated to 2026+ (the year this practice began,
   confirmed by the user and the NSE circular).

Both feed into `get_trading_days()`, which now unions weekday-minus-
holidays with special-session dates from the persistent record
`data/reference/special_trading_sessions.csv`. No new fetch/download
logic was needed: `nse_equity_acquisition_engine.main()` (already run
daily via `daily_refresh.py`) now also calls `update_nse_holidays()` +
`refresh_special_sessions()` at startup, and the EXISTING
`validate_archive() -> refresh_missing_dates() -> backfill_missing_dates()`
pipeline automatically treats these as expected dates and backfills any
gap through the same NSELIB-primary/archive-fallback path used for
every other date.

## Backfill

Seeded 2010-2025 Muhurat dates (verified via web search, cross-checked
against known Diwali dates) plus 2026-02-01 (Budget Day, the immediately
known gap). Of the dates that actually landed on a weekend (others were
weekdays, already covered by normal acquisition, no gap existed):

- Downloaded successfully: 2019-10-27, 2020-11-14, 2023-11-12, 2026-02-01
- Unavailable at NSE's own archive (confirmed `FileNotFoundError`, not
  a bug -- regular weekday data from the same years downloads fine via
  the identical mechanism): 2013-11-03, 2016-10-30

## Verification

267/267 tests pass. Live-verified: `refresh_special_sessions()` correctly
auto-detected 2026-11-08 as this year's Muhurat date from NSE's live
calendar; `get_trading_days('2026-01-28','2026-02-05')` correctly
includes 2026-02-01 (Sunday); the 4 recoverable historical gaps
downloaded real trading data (1471-2412 symbol rows each, not empty).

## Files changed

- engines/common/config.py -- SPECIAL_SESSIONS_FILE path constant
- engines/common/holiday_engine.py -- special-session detection + get_trading_days() union
- engines/acquisition/nse_equity_acquisition_engine.py -- calls update_nse_holidays()/refresh_special_sessions() in main()
- data/reference/special_trading_sessions.csv -- new, force-tracked in git (same precedent as nse_holidays.csv)
- docs/decisions/ADR-023-Special-Trading-Session-Detection.md -- new
- CLAUDE.md, data/CLAUDE.md, engines/common/CLAUDE.md, docs/CLAUDE.md -- edge-case notes updated, stale HolidayEngine class-based example fixed to the real function-based API, ADR counter corrected (022 was already used for ADR-022 AstroFinance)

---

# Version 4.50.0

Themed scrollbar (app-wide)

Date: 2026-07-15

Status: Completed

---

## Summary

User flagged the default OS scrollbar (chunky, light gray, Windows-classic
look) visible on the right edge of the stock chart page as clashing with
the platform's dark navy theme. No custom scrollbar styling existed
anywhere in the app before this -- every scrollable element used the
browser default.

## Change

Added a global themed scrollbar in `index.css`, applied via the universal
selector so it covers every scrollable container app-wide, not just the
one page it was noticed on: thin (10px), fully rounded thumb using
`background-clip: padding-box` so the padding ring always matches
whatever background it sits on (no color-mismatch halo across different
panel shades), colored from the existing theme tokens
(`--bg-border` at rest, lightening on hover, and the platform's blue
accent `--score-watchlist` while actively dragging). Firefox covered via
`scrollbar-width: thin` + `scrollbar-color`.

A handful of components (e.g. the chat sidebar) already had their own
inline `scrollbarWidth`/`scrollbarColor` styles using similar dark tones
-- left untouched, no conflict, inline styles simply take precedence on
those specific elements. KLineChart Pro's own vendor scrollbar (settings
panel) is also untouched, already using its own theme variable.

## Verification

`npx vite build` clean; confirmed the new `::-webkit-scrollbar` rules are
present in the compiled CSS bundle.

## Files changed

- frontend/src/index.css -- themed scrollbar rules (webkit + Firefox)

---

# Version 4.49.2

StocksPage chart -- correction: restore volume bars, remove only the badge

Date: 2026-07-15

Status: Completed

---

## Summary

v4.49.1 over-corrected: removed the entire volume pane (bars included)
when the user only wanted the right-side "last value" badge gone -- the
bars themselves are wanted.

## Change

Restored the `HistogramSeries` volume pane (bars visible again, same
`scaleMargins` as before). This time only `lastValueVisible: false` and
`priceLineVisible: false` are set on the series -- these remove the
colored last-value badge and its dashed reference line on the right
axis specifically, without touching the bars themselves. Crosshair
handler again reads volume from `param.seriesData.get(vol)` (the
`volumeByTime` map from v4.49.1 was removed as unnecessary now that the
series exists again).

## Verification

`npx tsc --noEmit` and `npx vite build` both clean.

## Files changed

- frontend/src/pages/StocksPage.tsx -- restored volume series/bars, lastValueVisible:false + priceLineVisible:false instead of removing the pane

---

# Version 4.49.1

StocksPage chart -- removed redundant volume pane

Date: 2026-07-15

Status: Completed

---

## Summary

User pointed out the volume histogram bars (and their right-side axis
badge showing the current bar's raw volume) at the bottom of the
StocksPage inline chart duplicated what the OHLCV footer already shows
(added in v4.49.0's crosshair fix), and asked for it removed.

## Change

Removed the `HistogramSeries` volume pane entirely -- both the bars and
its own price-scale axis/badge on the right. Volume is still available
for the hover footer: a `volumeByTime` ref (`Map<Time, number>`) is
populated alongside the candlestick data whenever bars load, and the
crosshair handler looks up the hovered bar's volume from that map
instead of from a rendered series. `HistogramSeries`/`HistogramData`
imports removed as they're now fully unused.

## Verification

`npx tsc --noEmit` and `npx vite build` both clean.

## Files changed

- frontend/src/pages/StocksPage.tsx -- removed volume series/pane, added volumeByTime lookup for the footer

---

# Version 4.49.0

Squared price-adjustment bug (historical OHLCV corruption) + chart crosshair fixes

Date: 2026-07-15

Status: Completed

---

## Summary

User used the new Snapshot button (v4.48.1) to save a TATASTEEL chart and
spotted a ~10x price/volume discontinuity spanning 2018-03-19 through the
window where the stock's rights-issue partly-paid shares traded as a
separate series. Traced to a real, systemic bug in
engines/analytics/price_adjustment_engine.py, fixed, and the full
historical cache rebuilt. Separately, user reported the chart's OHLCV
readout never updates on hover and a horizontal line appeared frozen at
the last close instead of tracking the cursor -- both fixed in the same
pass.

## Root cause: adjustment factor squared on multi-series days

`adjust_bhavcopy_file()` joined the per-symbol adjustment-factor lookup
onto each day's bhavcopy via `.merge(df[["SYMBOL","TRADE_DATE"]], on="SYMBOL")`
without deduplicating `df` first. On any day a symbol had more than one
bhavcopy row -- e.g. `EQ` plus a rights-issue partly-paid series like `E1`,
which NSE trades as a separate line for months after a rights issue -- the
join matched the same real adjustment factor once per row, and the
subsequent `.groupby(["SYMBOL","TRADE_DATE"])["ADJ_FACTOR"].prod()` then
multiplied those duplicates together, squaring the factor.

Concretely for TATASTEEL: its real adjustment factor is 0.1 (the 2022
face-value split, Rs 10 -> Re 1). From 2018-03-19 (when its rights-issue
partly-paid shares, series "E1", started trading alongside "EQ") until
those shares stopped appearing as a separate series, every historical
date in that window got 0.1 x 0.1 = 0.01 applied instead of 0.1 -- an
extra, spurious 10x on price (divided) and volume (multiplied). Confirmed
by reading the raw bhavcopy directly: 2018-03-19 EQ close was genuinely
574.95 (smooth vs. the prior day's 600.2), but the adjusted cache showed
5.7495 (574.95 x 0.01) instead of the correct 57.495 (x 0.1).

This is systemic, not TATASTEEL-specific: any symbol with a real
historical adjustment factor that also ever had a multi-row bhavcopy day
(rights issue, warrant, DVR, etc.) within that factor's backward-adjustment
window was affected.

## Fix

One-line fix in `adjust_bhavcopy_file()`: `.drop_duplicates()` on the
`[SYMBOL, TRADE_DATE]` frame before the merge, so each corporate action's
factor is joined exactly once per (symbol, date) regardless of how many
series rows exist for that symbol that day.

## Rebuild

Full historical rebuild required (`adjust_all(full_rebuild=True)`) since
the corruption was baked into `data/NSE/adjusted_equity/` (an entire
historical era of prices for affected symbols, not just isolated bad
rows). Then the downstream `stock_history` cache also needed a full
rebuild (`StockHistoryBuilder(full_rebuild=True)`) -- its incremental
mode keys off the trade date embedded in the bhavcopy filename, not file
mtime, so it would never have noticed the underlying content changed for
old dates.

- `adjust_all(full_rebuild=True)`: 7,835 files, 0 errors, 1,244.6s (~21 min)
- `StockHistoryBuilder(full_rebuild=True)`: 5,208 symbols, 496.0s (~8.3 min)
- Both run outside market hours (G-A-04)

## Verification

TATASTEEL: 2018-03-16 close 60.02 -> 2018-03-19 close 57.495 (smooth,
was 5.75 before the fix). Scanned all 5,194 bars of TATASTEEL's full
history (2005-2026) for any single-day move >30%: zero flags after the
fix (previously had one exactly at the bug boundary).

Blast radius: of 100 symbols with both a rights issue and a real
adjustment factor somewhere in their history, precisely **38** had an
actual multi-row bhavcopy day and were genuinely at risk of the bug --
including RELIANCE, GRASIM, UPL, GODREJCP, FEDERALBNK, CHOLAFIN,
BAJFINANCE, BAJAJFINSV, CANBK, and 29 others (full list in commit).

Spot-checked ADANIENT and CANBK (both in the at-risk list) for remaining
large single-day moves: both flagged one, but both are genuine historical
events, not bugs -- ADANIENT's 2015-06-03 drop (637 -> 109.75) matches a
"Scheme Of Arrangement" (its 2015 demerger of Adani Ports/Power/
Transmission, correctly left un-adjusted since demergers aren't a clean
back-adjustment ratio); CANBK's 2017-10-25 jump (317.1 -> 439.9, present
identically in the RAW bhavcopy) matches the well-documented PSU bank
rally following the Oct 24, 2017 government recapitalization
announcement. BAJFINANCE (also at-risk) came back completely clean.

## Chart crosshair fixes (StocksPage.tsx, same session)

Two related complaints on the same chart: the OHLCV footer (O/H/L/C/Vol)
was hardcoded to always show the latest bar (`ohlcv.bars.at(-1)`), never
wired to hover at all; and a horizontal line appeared frozen at the last
close rather than tracking the cursor -- this was lightweight-charts'
default `priceLineVisible: true` behavior on the candlestick series (a
permanent dashed reference line at last close, unrelated to and easily
mistaken for the crosshair, which is a separate feature).

Fixed: `chart.subscribeCrosshairMove()` now drives a `hoverBar` state
that the OHLCV footer reads in preference to the latest bar (falls back
to latest when the cursor leaves the chart), with the hovered bar's date
now shown too. `priceLineVisible: false` removes the static reference
line entirely, leaving only the real (cursor-tracking) crosshair.

## Files changed

- engines/analytics/price_adjustment_engine.py -- drop_duplicates() fix
- frontend/src/pages/StocksPage.tsx -- hoverBar state, subscribeCrosshairMove, priceLineVisible:false, OHLCV footer now hover-driven
- data/NSE/adjusted_equity/**/*.csv,*.parquet -- full rebuild (gitignored, not committed)
- data/cache/stock_history/*.parquet -- full rebuild (gitignored, not committed)

---

# Version 4.48.1

StocksPage inline chart -- Snapshot button

Date: 2026-07-15

Status: Completed

---

## Summary

User asked for a snapshot button on "the stock page chart." Two charts
exist in the app: StocksPage.tsx's inline lightweight-charts candlestick
(no snapshot capability) and FullChartPage.tsx's KLineChart Pro full-page
chart at /fullchart/:symbol (already had a working Snapshot button, built
pre-session). StockDetailPage.tsx (/stocks/:symbol) has no chart at all.
Clarified via AskUserQuestion -- user wants it on the StocksPage inline
chart, so users don't have to navigate away just to save an image.

## Change

Added `takeSnapshot()` to StocksPage.tsx using lightweight-charts v5's
native `IChartApi.takeScreenshot()` (returns an HTMLCanvasElement
directly, composites all panes correctly) -- simpler and more robust than
FullChartPage's own manual multi-canvas compositing workaround, which
was needed there because `@klinecharts/pro`'s public API doesn't expose
the underlying chart's native export method. Button placed in the chart
toolbar next to Reset, with the same "Saved!" flash-feedback pattern
FullChartPage already uses. Downloads `{SYMBOL}-{timeframe}-{date}.png`.

## Verification

`npx tsc --noEmit` and `npx vite build` both clean. Frontend dev server
confirmed serving /stocks and /stocks/RELIANCE (200). Could not click-test
the actual download in a browser -- no browser automation available in
this session; typecheck/build/serve confirmed, live click-through not.

## Files changed

- frontend/src/pages/StocksPage.tsx -- snapFlash state, takeSnapshot(), Snapshot button

---

# Version 4.48.0

Phase ASTRO-FIX follow-up -- per-stock Kundli signal wired into ML feature pipeline

Date: 2026-07-15

Status: Completed

---

## Summary

User asked whether personal Kundli was covered by predictive astrology and
whether ML had access to all of it. Direct grep of engines/ml/
feature_engineering.py confirmed ML had exactly ONE astrology field --
astro_score, joined at SECTOR granularity from astro_signals.csv -- with
zero visibility into the richer per-stock kundli_signals.csv (dasha lord,
yogas, natal score) generated during Phase ASTRO-FIX, or into any
predictive-astrology depth at all. User asked to fix the gap.

## Change

engines/ml/feature_engineering.py: new `_add_kundli_signal()` method joins
kundli_signals.csv onto the feature matrix by symbol (not sector), adding
four new features: `kundli_score` (the stock's own natal-chart score,
renamed from the source file's astro_score to avoid colliding with the
existing sector-level column), `kundli_yoga_score` (sum of YOGA_FINANCIAL
deltas for yogas present in the chart, reusing kundli_engine.py's existing
scoring table rather than re-deriving one), `kundli_yoga_count`, and
`kundli_dasha_benefic` (1 if the active Mahadasha lord is a natural
benefic -- Jupiter/Venus/Mercury -- matching astro_engine.py's existing
classification for consistency).

Also updated accumulation_model.py and bull_run_model.py's hardcoded
FEATURE_COLS lists to include the four new columns -- these lists are
separate from feature_engineering.py's output columns and do NOT
auto-sync (this exact staleness pattern silently dropped ~37 columns from
training before Phase V-DATA caught it; deliberately checked for it here
rather than assuming the new columns would be picked up automatically).

## Verification

Full retrain executed: feature_engineering -> accumulation_model ->
bull_run_model -> ml_scorer, 2378 symbols. Confirmed via meta.json
feature_names that all 4 kundli_* columns are present in both trained
models (86 total features, up from 82). kundli_score coverage: 86.3%
(better than astro_score's 69.6%, since kundli_signals.csv is per-symbol
rather than sector-level and doesn't lose coverage to sector-mapping
gaps). Test suite: 267/267 passed.

## Files changed

- engines/ml/feature_engineering.py -- new _add_kundli_signal(), KUNDLI_SIGNALS path, 4 new feature_cols
- engines/ml/accumulation_model.py -- FEATURE_COLS extended
- engines/ml/bull_run_model.py -- FEATURE_COLS extended
- data/intelligence/ml_features/feature_matrix.parquet -- regenerated (92 cols, 2378 symbols)
- data/intelligence/ml_features/models/*.json -- retrained

## Not done

Personal Kundli data was correctly left out of ML entirely -- it's
per-user data, not a valid per-stock feature. Gann signals (numerology,
not astrology) also left out of this fix, matching the scope of the
question asked.

---

# Version 4.47.0

Phase ASTRO-FIX -- correctness, engine unification, and governance for the
astrology intelligence layer

Date: 2026-07-15

Status: Completed

---

## Summary

User requested deep research comparing the platform's astrology features
against classical predictive-astrology methodology (anchored by *Star
Guide to Predictive Astrology*, Pandit K.B. Parsai), producing a gap
analysis and roadmap. A background codebase audit found two real defects
alongside the methodology gaps -- this phase fixed those defects and
closed the governance/documentation gap; deeper methodology work
(Bhava Phal, Ashtakavarga, Shadbala, signal validation, Trade Conviction
integration) is scoped as follow-on phases in ADR-022, not yet built.

## Bug fixed: astro_engine.py tropical/sidereal mismatch

`astro_engine.py` computed planetary longitudes as tropical (PyEphem,
epoch=J2000, no ayanamsha correction) but labeled the resulting signs
with Vedic/sidereal names -- every sector's "planet in sign X" reading
was wrong by the full ~24 degree Lahiri ayanamsha offset. Fixed by
delegating sign placement to Swiss Ephemeris's native FLG_SIDEREAL
calculation, the same path kundli_engine.py uses. A second, independent
bug surfaced during verification: PyEphem's Ecliptic(epoch=J2000) is not
precessed to the date, which alone introduced a further ~0.36 degree
error as of 2026 -- invisible until cross-checked directly against
kundli_engine.py's output for the same instant. Both fixed by the same
change. Also switched Rahu/Ketu from a hand-rolled mean-node formula to
Swiss Ephemeris's True Node, matching kundli_engine.py (mean vs true node
can differ by up to ~1.5-2 degrees).

## Engine unification: two Kundli calculators, one calculation core

engines/intelligence/kundli_engine.py (stock/company charts, Swiss
Ephemeris, exact ayanamsha) and engines/ai/chatbot/tools/
kundli_calculator.py (personal charts, PyEphem, a linear-approximation
ayanamsha) were independent pipelines that could disagree on the same
chart. kundli_calculator.py now delegates all position/Ascendant/
ayanamsha math to a module-level KundliEngine instance; its own richer
feature set (Panchang, doshas, Lal Kitab remedies, city geocoding,
functional-nature/yogakaraka analysis, formatted report) is unchanged.
Verified: both paths now produce identical Lagna/planet positions for
identical input (previously up to ~2 degrees apart).

## Spike: NSE listing-time approximation confirmed correct, not arbitrary

The stock Kundli's 10:00 IST listing-moment default was investigated
rather than assumed away. Confirmed via NSE's own documented Special
Pre-Open Session procedure (mandatory for every new listing, SEBI-wide):
price discovery runs 09:00-09:45 IST, normal trading commences at 10:00
IST. This is the genuine, standard first-trade moment for virtually every
NSE listing -- not a guess. Documented with citation in kundli_engine.py
and docs/modules/ASTRO.md; one known exception (rare ceremonial "Muhurat"
listings) is flagged for future handling, not yet built.

## Bulk archives generated

data/intelligence/kundli_signals.csv (2053 symbols) and
data/intelligence/gann_signals.csv (2052 symbols) had never been
bulk-run -- every stock Kundli view was computed live with no historical
archive. Both bulk jobs run successfully (~19s and ~1.5s respectively,
run outside market hours per guardrail G-A-04). This also unblocks a
future signal-efficacy validation pass (ADR-022 roadmap: ASTRO-VALIDATE).

## RAG index retired, not deleted

data/intelligence/rag_knowledge/faiss/faiss_ASTRO.index (3173 vectors)
had zero matching rows in documents.jsonl -- built from source PDFs that
no longer exist on this machine (confirmed via filesystem search).
Renamed to `.retired` (reversible) rather than deleted. Separately
confirmed retriever.py's DOMAIN_KEYWORDS never routes queries to the
ASTRO domain regardless of index state -- flagged as a follow-on fix.

## Governance gap closed

Five production-wired engines (astro_engine.py, kundli_engine.py,
gann_engine.py, kundli_interpretator.py, kundli_calculator.py) existed
with no docs/modules/ entry, no ADR, and no entry in engines/CLAUDE.md's
directory index or MODULE_REGISTRY.md, despite being scheduled in
daily_refresh.py. Closed via: docs/decisions/ADR-022-AstroFinance-Vedic-
Intelligence-Layer.md, docs/modules/ASTRO.md, MODULE_REGISTRY.md Module
19, engines/intelligence/CLAUDE.md active-engines table, and a targeted
fix to engines/CLAUDE.md's stale top-level directory map. Also fixed a
stale/wrong file reference in MASTER_ROADMAP.md's Phase AF entry (cited
a file path, engines/astro/planetary_intelligence_layer.py, that never
existed).

## Files changed

- engines/intelligence/astro_engine.py -- sidereal fix, True Node, ayanamsha exposed in market_astro_context.json
- engines/intelligence/kundli_engine.py -- documented the NSE 10:00 listing-time citation (no calculation change)
- engines/ai/chatbot/tools/kundli_calculator.py -- delegates position/Ascendant/ayanamsha math to KundliEngine; removed unused math import and the linear-ayanamsha/mean-node functions it replaced
- engines/ai/chatbot/tools/data_tools.py -- corrected stale PyEphem docstring/error text on generate_personal_kundli
- requirements.txt -- added pyswisseph==2.10.3.2, ephem==4.2.1
- data/intelligence/kundli_signals.csv, gann_signals.csv -- newly bulk-generated
- data/intelligence/kundli/*.json -- 2053 per-symbol chart cache files, newly generated
- data/intelligence/rag_knowledge/faiss/faiss_ASTRO.index[_ids.json] -- retired (renamed, not deleted)
- docs/decisions/ADR-022-AstroFinance-Vedic-Intelligence-Layer.md -- new
- docs/modules/ASTRO.md -- new
- docs/governance/MODULE_REGISTRY.md -- Module 19 added
- docs/governance/MASTER_ROADMAP.md -- Phase AF entry corrected
- engines/CLAUDE.md, engines/intelligence/CLAUDE.md -- astro engines registered

## Not done in this phase (see ADR-022 roadmap)

Bhava Phal (full 12-house analysis), Ashtakavarga, Shadbala, Varshphal,
Trade Conviction integration, signal-efficacy validation, North/South
Indian chart rendering. All scoped, none built -- awaiting user
prioritization of the next phase.

---

# Version 4.46.0

Phase V-DATA-3 -- "Recently Asked" panel: chat signal as display-only,
never a ranking input

Date: 2026-07-13

Status: Completed

---

## Summary

Scoped and built the "chat history nudging alert/screener ordering"
concern from the original data-access audit. Design principle established
via user confirmation: chat signals may only affect DISPLAY, never the
underlying conviction/ML/screener ranking math -- mixing "what you're
curious about" into "what the data says is objectively good" would be the
same category of silent-corruption mistake as the STRONG_CANDIDATE bug
fixed in Phase V-DATA-2, just self-inflicted instead of inherited.

Confirmed scope with the user: a dedicated "Recently Asked" panel (purely
additive, doesn't touch any ranked list), built now with an honest
empty-state rather than deferred, since it activates naturally as usage
grows and costs nothing to ship early.

## Bug found while building: symbol extraction was Latin-script only

Inspecting the real conversation_log.csv (32 turns) to design the panel
found the user has been talking to Veda almost entirely in **Hindi**
(Devanagari voice queries), asking about "रिलायंस" (Reliance) repeatedly --
but chat_analytics_engine.py's existing symbol-extraction regex
(`[A-Z][A-Z0-9&-]{2,}`) only matches Latin uppercase tokens. It has been
silently missing essentially all real usage on this Hindi-default voice
platform. Building the panel on the existing pipeline would have shown
almost nothing.

## Fix: capture symbols from actual tool calls, not text regex

Language-agnostic by construction -- a Hindi voice query that resolves to
get_stock_detail(symbol="RELIANCE") internally is captured as "RELIANCE"
regardless of what script the user typed in.

- engines/ai/chatbot/chat_engine.py: new `self.last_symbols` list, reset
  each turn, populated whenever a tool call's arguments include a `symbol`
  key (works for all 10+ symbol-taking tools automatically, no per-tool
  wiring needed).
- backend/routers/chat.py: `ChatResponse` gained `symbols_discussed: list[str]`.
- backend/routers/voice.py: `LogRequest` gained `symbols: list[str]`,
  persisted as a comma-joined column. One-time schema migration
  (`_migrate_log_schema_if_needed`) added: the existing conversation_log.csv
  had a 10-column header pre-dating this field; appending 11-column rows
  under the old header would have corrupted the file for any reader, so
  the migration rewrites the file once with the new column added (empty
  for historical rows) before the first post-upgrade append.
- frontend/src/pages/ChatPage.tsx: `logTurn()` now threads
  `data.symbols_discussed` from the chat response into the `/api/voice/log`
  payload.
- engines/research/chat_analytics_engine.py: `_symbols()` now prefers the
  new `symbols` column when present, falling back to the old regex only
  for historical rows that predate it (or turns where no symbol-taking
  tool happened to be called).

## Separate finding, flagged not fixed: Hindi company-name resolution

While testing the new pipeline, found the LLM sometimes resolves a Hindi
company name to the WRONG stock entirely (e.g. "रिलायंस" (Reliance)
answered with CORONA's data) -- likely worse today with Groq/Gemini
rate-limited and a weaker fallback provider answering. This is a real
chatbot accuracy issue, not a bug in the new capture pipeline (which
correctly recorded whatever symbol the tool call actually used) --
flagged as a separate, out-of-scope finding rather than folded into this
phase.

## New: Dashboard "Recently Asked" panel

frontend/src/pages/Dashboard.tsx: new card between the Command Strip and
the instrument row, reading /api/voice/analytics' existing `top_symbols`
field (no new backend endpoint needed once the pipeline was fixed).
Symbol chips show mention count + relative last-asked time, link to the
stock page. Two distinct empty states: "not enough chat history yet" vs
"no specific stocks identified yet" (some turns logged, but no symbol
tool calls captured -- e.g. pure market/sector questions).

Verified end to end with real API calls (not just code review): an
English stock query correctly captured its symbol; the /api/voice/log
migration was tested directly (old rows show blank symbols, new row
shows the value); chat_analytics_engine.py re-run confirmed the symbol
flows through to chat_analytics.csv; the Dashboard panel screenshot
confirmed the live chip renders correctly.

---

# Version 4.45.0

Phase V-DATA-2 -- Fix stale STRONG_CANDIDATE/AVOID label taxonomy (9 files)

Date: 2026-07-13

Status: Completed

---

## Summary

Follow-up to Phase V-DATA: 9 files compared the RULE-BASED label column
(bull_run_probability.csv's `label` / portfolio's `bull_run_label`) against
a taxonomy (STRONG_CANDIDATE, AVOID) the platform stopped producing a while
back in favor of the current 6-value Wyckoff-aligned scheme (BULL_RUN,
EMERGING, WATCHLIST, NEUTRAL, ACCUMULATION, MARKDOWN). Every one of these
checks has been silently dead code. Root cause of the blast radius:
engines/intelligence/CLAUDE.md itself documented the old taxonomy as
current, so nothing flagged the mismatch to a reader.

## Real-world impact verified before and after the fix

- **Conviction screener's "red flag" exclusion was a no-op.** `base =
  base[base["label"] != "AVOID"]` never matched anything, since no row has
  ever had label=="AVOID" in the current taxonomy -- MARKDOWN-labelled
  (actively declining) stocks were never actually filtered out of the
  platform's flagship efficacy-weighted screener. Fixed and verified: 0
  MARKDOWN stocks now appear in the 1,562-row screener universe (was
  previously unfiltered).
- **RAG knowledge base never described the platform's best stocks
  correctly.** document_builder.py's stock-document filter used EMERGING/
  STRONG_CANDIDATE -- BULL_RUN stocks (score >= 60, confirmed uptrend) were
  either excluded entirely or, worse, generated documents that said "A
  score above 65 puts this stock in STRONG_CANDIDATE territory" -- a label
  that doesn't exist. Rebuilt: all 500 stock documents now correctly say
  "Accumulation label is BULL_RUN" where applicable; FAISS + BM25 indexes
  rebuilt on the corrected corpus and live-verified via test queries.
- **Stock detail thesis generation gave the platform's best label (and its
  newest label, ACCUMULATION) the LEAST informative response** -- both
  fell through to a bare "Bull Run Score X/100." fallback instead of the
  rich narrative EMERGING/WATCHLIST/NEUTRAL stocks got. Fixed with
  dedicated BULL_RUN and ACCUMULATION branches in backend/routers/
  stocks.py's thesis builder (4 separate call sites in this file needed
  the same fix).
- **Portfolio and broker "key signal" logic never fired STRONG BUY SIGNAL
  or REVIEW POSITION** for any position, and had no branch at all for
  ACCUMULATION. Fixed in both engines/portfolio/portfolio_engine.py and
  engines/broker/sync_engine.py (added a distinct "BASE BUILDING" output
  for ACCUMULATION to avoid colliding with the pre-existing "ACCUMULATION"
  text used for EMERGING positions in the same function).
- **Backtest prioritization never favored the platform's strongest label**
  -- fixed in engines/backtest/backtest_engine.py; also added ACCUMULATION
  to the priority set (a genuinely new label with no old-taxonomy
  equivalent, worth prioritizing for backtest focus).
- **report_generator.py's color/label map was missing 2 of 6 current
  labels entirely** (ACCUMULATION, MARKDOWN never had an entry) and used
  wrong keys for the other 2 -- since lookup falls back to NEUTRAL styling
  on a miss, the best AND worst stocks in every generated report were both
  rendering as bland amber "neutral". Rebuilt to the full current 6-value
  scheme with a purple ACCUMULATION swatch (matching the color already
  used for this label elsewhere in the platform, e.g. Dashboard's breadth
  donut).
- theme_intelligence_engine.py's BULL_RUN counter was reading 0.
- engines/intelligence/CLAUDE.md's Phase 8B documentation corrected to the
  actual current Wyckoff-aligned thresholds and label logic (was
  documenting the taxonomy that caused this entire bug).

## Fixed but NOT a rule-based-label bug (astro/kundli's own AVOID)

engines/intelligence/astro_engine.py and kundli_engine.py/kundli_
interpretator.py use "AVOID" as one of their OWN action values (BUY/HOLD/
CAUTION/EXIT/AVOID) -- a completely different, correct, unrelated system.
Left untouched.

Verified: full test suite 267/267; conviction_screener_engine.py,
document_builder.py, faiss_indexer.py, bm25_indexer.py all re-run live
with before/after data checks (not just code review) confirming each fix
actually changes behavior as intended.

---

# Version 4.44.0

Phase V-DATA -- Full data coverage for Veda + ML feature/label completeness

Date: 2026-07-13

Status: Completed (core scope); 2 items flagged pending, 1 new bug found and deferred

---

## Summary

User audit request found Veda (chatbot) had only 14 tools, missing entire
platform layers (fundamentals, technical indicators, shareholding,
announcements, conviction screener, deal tape, raw price history), and that
the two ML models were silently training on a stale ~40-column feature
list while the feature matrix already computed 77 columns -- everything
from Phase 12A onward (valuation, RSI/MACD/ADX/Bollinger, theme/news/
insider/concall sentiment, consensus, forward-return score) was being
generated and then ignored at training time. A deeper look also found the
label taxonomy itself (AVOID/STRONG_CANDIDATE) didn't match what
bull_run_probability_engine.py has produced for a while (BULL_RUN/
ACCUMULATION/MARKDOWN/etc.) -- so those rows were silently training as
NEUTRAL, corrupting a small but meaningful slice of the target.

## 1. Veda tool registry: 14 -> 23 tools

New tools (engines/ai/chatbot/tools/data_tools.py + tool_registry.py):
get_stock_fundamentals, get_shareholding_pattern, get_stock_announcements,
get_management_sentiment, get_corporate_action_history, get_conviction_picks
(exposes Phase SA-1's efficacy-backtested screener -- was completely
unreachable before), get_deal_tape (today's sequence-paired transaction
records), get_price_history (raw OHLCV from the stock_history parquet
cache -- closes the "no exact price data" gap), get_technical_screener
(RSI/MACD/Bollinger/ADX condition screening).

get_stock_detail and the shared _enrich_with_technical() helper (also used
by get_top_stocks/get_fno_stocks/get_stocks_by_sector) now carry the FULL
technical set -- rsi, macd_line/signal/hist/cross, atr_pct, bollinger
bands, adx+direction, obv_signal -- plus watchlist metrics (rvol, 30D
relative strength, 5D delivery%). Previously only trend_signal/vs_dma_200/
prox_52w_high/close_now were exposed, and get_stock_detail's own inline
enrichment carried a DIFFERENT subset than the list-returning tools,
an inconsistency now unified into one shared helper.

intent_router.py domain hints updated so the LLM actively reaches for the
new tools (e.g. "PREFER get_conviction_picks() over get_top_stocks() for
what-should-I-invest-in questions -- it's efficacy-backtested, not
rule-based").

Verified: all 10 new/changed functions tested directly (no exceptions,
correct schemas) plus 2 live end-to-end /api/chat calls through actual
LLM tool-calling (RSI/MACD/ADX synthesis, HIGH-conviction picks with
cross-referenced sector data) -- confirmed the model uses the new data
correctly, not just that the plumbing exists.

## 2. ML feature + label completeness

**Bug found: FEATURE_COLS in accumulation_model.py and bull_run_model.py
was stale.** Both trained on ~40 columns; feature_matrix.parquet had 77.
Everything from Phase 12A onward (opm_pct, roce_pct, valuation, RSI/MACD/
ATR/Bollinger/ADX, theme scores, news sentiment, insider signals, concall
sentiment, consensus_score, forward_return_score) was computed every run
and then silently never used to train either model. Synced both
FEATURE_COLS lists to the full available set.

**New feature sources wired into feature_engineering.py** (77 -> 88
columns): watchlist_metrics (rvol, 30D relative strength, 5D delivery% --
distinct from the existing vol_ratio, which is a longer-window figure),
holding_trends QoQ deltas + conviction_signal (direction of promoter/FII/
DII stake change, not just the level the platform already had), management
sentiment (AI-scored tone), and astro_signals sector score (joined via
each stock's sector -- astro data is sector-granularity, not per-symbol).
Coverage: 70-99% for most; ai_tone_score is sparse (1.8%, reflecting
genuine underlying data sparsity in management_sentiment.csv, not a
pipeline bug) -- tree models handle missing values natively so this
doesn't block training, just contributes less signal for now.

**Bug found + fixed: label taxonomy mismatch.** feature_engineering.py's
LABEL_MAP mapped AVOID/STRONG_CANDIDATE -- a taxonomy
bull_run_probability_engine.py no longer produces. Every row labeled
BULL_RUN, ACCUMULATION, or MARKDOWN (the labels the model most needs to
distinguish) fell through .fillna(1) into the NEUTRAL bucket. Confirmed by
the retrain itself failing outright ("Invalid classes inferred... Expected
[0,1,2], got [1,2,3]" -- only 3 of 5 expected classes were ever present).
Fixed to the actual 6-value taxonomy (MARKDOWN=0, NEUTRAL=1,
ACCUMULATION=2, WATCHLIST=3, EMERGING=4, BULL_RUN=5); accumulation_model's
binary target threshold updated from >=3 to >=4 to preserve its intended
meaning (EMERGING or BULL_RUN, was EMERGING or the now-nonexistent
STRONG_CANDIDATE); bull_run_model's LABEL_WEIGHTS, predicted_label array,
and prob_* output columns updated to the 6-class scheme.

Full retrain executed: feature_engineering -> accumulation_model ->
bull_run_model -> ml_scorer, all clean, ml_scores_combined.csv
regenerated for 2,370 symbols. Suite 267/267 green; verified live against
/api/stocks/{symbol} (ml_scores nested object correctly populated).

## 3. Chat-to-ML training -- clarified, not built (by design)

Confirmed via code trace: conversation_log.csv is written only by voice.py's
/log endpoint and read only by chat_analytics_engine.py, which produces
pure usage/demand metrics (top intents, voice/text split, most-asked
symbols) -- zero connection to engines/ml/. This is correct and should stay
that way: chat content does not predict stock returns (wrong causal
direction), so it must never become a feature in the return-prediction
models. What COULD legitimately happen -- a separate personalization/
demand-weighting layer using chat signals to influence alert/screener
ordering -- is a different system with real design tradeoffs (risks
reinforcing confirmation bias) and was NOT built; flagged for explicit
scope confirmation before any implementation.

## Found but NOT fixed (separate, pre-existing bug, flagged for a future phase)

9 files compare against the label string "STRONG_CANDIDATE" (and some
against "AVOID") on the RULE-BASED label column (bull_run_probability.csv's
`label` / portfolio's `bull_run_label`) -- NOT the ML label this phase
touched. That column has used BULL_RUN/ACCUMULATION/MARKDOWN for a while;
these checks have been dead code for an unknown period: backend/routers/
stocks.py (STRONG BUY thesis branch), backend/routers/report_generator.py
(color/label mapping), engines/portfolio/portfolio_engine.py (STRONG BUY /
REVIEW POSITION key signals), engines/broker/sync_engine.py (order
labeling), engines/backtest/backtest_engine.py (stock prioritization),
engines/ai/knowledge/document_builder.py + retriever.py (RAG document
generation), engines/intelligence/theme_intelligence_engine.py (signal
counting). Out of scope for this phase -- flagged, not fixed.

---

# Version 4.43.0

Phase V3.4 -- Veda field fixes: activation, barge-in, greetings, read-vs-present

Date: 2026-07-12

## 2026-08-15 — VEDA-P015-RX

Remediated D4/Chaturthamsha routing in the existing Varga engine. D4 now uses the versioned four-quarter 1st/4th/7th/10th sign mapping, with boundary, wraparound, planetary and Ascendant validation. Calculation status is validated; interpretation remains not validated and P029's D1-first trust gate is unchanged. No property rules, RAG content, provider calls or P029-R1 work were added.

Date: 2026-07-12

## 2026-08-15 — VEDA-KNOW-PROP-001

Completed the classical property, residence and D4 source-validation audit. Existing P029 behavior remains unchanged. D4 is calculation-available with conditions but not method-validated for production interpretation; the current generic branch differs from the inspected 1/4/7/10 reference mapping. Property rules, karaka claims, timing heuristics and subtype claims remain component-level research candidates. `P015-RX_REQUIRED` is recorded; no P029-R1/P030 work, RAG rebuild, or Approved Core promotion occurred.

Date: 2026-07-12

## 2026-08-15 — VEDA-P029

Implemented and froze the Property, Residence & Real-Estate synthesis domain. The deterministic layer separates ownership, acquisition, residence stability/change, domestic comfort, inheritance, sale, construction, renovation, debt and dispute context; reuses P022 as financial context and P027 evidence structure; reports D4 as not validated; and blocks property-price, financial-advice and legal-advice outputs. P030 remains not started.

Date: 2026-07-12

## 2026-08-15 — VEDA-KNOW-COMPAT-001

Completed the classical compatibility source-validation audit for P028-R1. Directly inspected Saravali's Asta Koota reference and the Future Samachar horoscope-matching reference, recorded source/variant/provenance limits, compared all eight current Kuta components, and retained executable tables as `RESEARCH_CANDIDATE`. No Approved Core promotion, RAG rebuild, production code change, Manglik implementation, or predictive-status change was made. Evidence: `docs/current-state/know-compat-001/`.

Date: 2026-07-12

Status: Completed

---

## Summary

Four user-reported issues on the Chat page's voice assistant: unreliable
wake-word activation, unable to interrupt her mid-speech by voice, no
natural greeting exchange, and "she starts reading all" (TTS speaking
entire data-heavy replies instead of a spoken summary).

## 1+2. Wake activation + voice barge-in (frontend/src/pages/ChatPage.tsx)

Root cause shared by both symptoms: the wake-word recognizer only inspected
`e.results[e.results.length - 1]` (the single newest recognition result).
In continuous mode, Chrome can finalize "Veda" into one result index and
then start a fresh index once the user keeps talking -- checking only the
newest index silently lost the wake word the moment the user said anything
after it. Fixed: match against the full accumulated transcript across all
result indices each time onresult fires.

Second fix, likely the larger contributor to "struggle to activate": wake
detection discarded any trailing speech and always played a canned greeting
then waited for a NEW utterance -- so a natural "Veda, what's the market
regime" got the command silently thrown away, and the user had to repeat
themselves after the chime without knowing why. Now the text after the
wake word is extracted; if it's 2+ words, it's sent immediately as the
command (skipping the greeting-then-listen round trip entirely). This same
code path handles barge-in (interrupting Veda mid-speech), so both wake
activation and voice interruption share the fix.

Extracted `sendVoiceCommand()` to avoid duplicating the "start a fresh
voice chat vs continue" branching between push-to-talk capture and the new
inline-command path.

## 3. Greeting exchange (new GREETING intent)

No greeting handling existed at all -- "Hi Veda" or "Good morning" fell
into RESEARCH intent and got the base "be concise, data-driven, never
speculate" system prompt, producing an awkward non-greeting reply.

- intent_router.py: GREETING_KEYWORDS + _is_greeting() -- matches short
  (<=6 word) greeting-only messages so "hi, what's the FII flow" still
  routes to MARKET, not GREETING.
- Dedicated _GREETING_PROMPT (not built on the data-driven base prompt):
  warm, brief, language-matching, feminine Hindi grammar reminder, no
  data/tool mention.
- chat_engine.py: GREETING skips RAG retrieval and the tools param
  entirely -- a "hi" must never trigger a market-data tool call, and skips
  the market-analyst voice addendum (the GREETING prompt already covers
  tone).

## 4. "She reads everything" (backend/routers/voice.py)

Two distinct failure modes found:
- Markdown bullet/numbered lists were never filtered (only markdown
  TABLES were) -- a bulleted stock list sailed straight through and got
  read line by line. Fixed: list-boundary detection cuts everything from
  the first bullet/numbered item onward.
- Bigger contributor, found via a live LLM reply: models avoid markdown
  lists under the voice addendum's own "no bullet lists" instruction, but
  still enumerate many stocks in flowing PROSE ("EBGNG ka score X hai...
  aur CORONA ka Y hai... aur MCX...") with no structural marker to cut on.
  Added a hard sentence-count backstop (MAX_SPOKEN_SENTENCES=4) -- verified
  against a real EBGNG/CORONA/MCX/INFY/TCS reply: correctly speaks the
  intro + EBGNG in full, drops the remaining 4 stocks. Decimal numbers in
  scores/prices ("64.24", "84.72") are protected from false sentence-split
  via digit lookaround on the split regex.
- Either truncation path now appends a short spoken trailer ("Full details
  are in the chat" / "पूरी जानकारी चैट में है।") so the user knows more
  detail exists rather than the reply just stopping abruptly.

---

## Older entries

Versions before 4.43.0 have been moved to keep this file fast to read.
See `docs/governance/CHANGELOG_ARCHIVE.md` for the full history (4.1.0 through 4.42.0).
## 2026-08-15 — VEDA-P030

Implemented and froze the Travel, Relocation & Foreign Residence synthesis domain. The deterministic layer separates short/long/repeated travel, domestic/foreign relocation, foreign residence, settlement, return, timing and cross-domain associations; reuses existing domain outputs; preserves the D4 calculation/interpretation gate; and blocks immigration, legal, financial and career-decision advice. P031 remains not started.

## 2026-08-15 — VEDA-P031

Authorized and implemented/froze the Spirituality, Dharma & Inner Development synthesis domain. P031 reuses existing governed chart, Dasha, Transit, Varga and P027 evidence infrastructure; separates dharma, religiosity, interest, practice, contemplation, detachment, pilgrimage, renunciation, householder spirituality and spiritual timing; gates D20 interpretation; and blocks enlightenment, moksha, sainthood, formal-renunciation, religious-authority and clinical-diagnosis certainty. P032 remains not started.

## 2026-08-15 — VEDA-KNOW-TRAVEL-001

Started the classical travel, relocation and foreign-residence source validation. Existing P030 knowledge was audited first. Hāyanaratna annual/Tājika journey material, Brihat Saṃhitā transit movement/return material, Brihat Jataka house nomenclature and pravāsa lexical evidence were recorded with method and historical-geography limits. Universal 12th-house permanent-settlement and Rahu-settlement claims were rejected; P030 remains frozen, D4 interpretation remains gated, no RAG or Approved Core change occurred, and P030-R1/P031 remain not started.

## 2026-08-15 — VEDA-KNOW-SPIRIT-001

Started classical spirituality, dharma and D20 source validation. BPHS passages were verified for D20 upasana scope and category-based Vimshamsha starts; VEDA's current generic D20 fallback is recorded as a material source-method mismatch. No D20 repair, P031-R1, P032, Muhurta or Prashna work was started.

## 2026-08-15 — VEDA-P015-RX2

Remediated governed D20 routing with `D20_VIMSHAMSHA_BPHS_CATEGORY_START_V1`. The existing Varga engine now uses BPHS category starts for movable, fixed and dual signs; legacy generic routing remains available only for explicit comparison. Independent 12×20 grid, boundary, modality, Ascendant, planet and node tests pass. Destination-sign mapping remains evidence-qualified, D20 interpretation remains not validated, and P031 remains D1-first.
## 2026-08-15 | VEDA-AUTOLOOP-R1

Started controller hardening: safe Codex execution is being made the default, with streaming event supervision, separate hard/idle timeout states, partial-completion recovery, blocker tracking, track switching and zero-progress metrics. Jyotisha capability and empirical statuses are unchanged.
## 2026-08-16 | VEDA-RM-002 METHOD_COMPARISON

Completed the bounded D20 method-variant comparison on 240 shared deterministic
longitude fixtures. The source-selected BPHS category-start route diverged from
the historical generic fallback on 220/240 fixtures and remains the better-
governed explicit default. The comparison is calculation-only: no empirical or
prospective evidence, interpretation activation, Approved Core promotion or
production behavior change occurred.

## 2026-08-16 | VEDA-RM-002 TAJIKA_FOUNDATION

Registered `VEDA-SRC-000012`, a scholarly Hāyanaratna annual-astrology edition,
and created a chapter-level source-to-contract register for annual-return
construction, Tajika aspects, configurations, Sahamas and annual-lord work.
Passage verification and formula reconciliation remain blocked; no runtime,
prediction, empirical/prospective evidence, Approved Core rule or RAG promotion
was changed.
## 2026-08-16 | VEDA-SIGNAL-BREAKTHROUGH-001

Established the first narrow source-governable EMP-050 event signal:
`VEDA-SIGNAL-MARRIAGE-OCCURRENCE-001`. The contract is based on the
Phaladeepika marriage passage describing a relevant Vimshottari Dasha lord
occupying, aspecting or owning the seventh house. The independently eligible
marriage sample is zero, so no pilot or production activation occurred.
EMP-025 remains sealed, PRED-M4 remains insufficient, and no RAG or Approved
Core change was made.
## 2026-08-16 | VEDA-EMP-MARRIAGE-010

Frozen ten distinct timed OGDB subjects with independently documented first
marriage events, deterministic chart snapshots, a 4/3/3 design/validation/
holdout split and pre-specified matched controls. The sanity pilot is blocked
pending independent control scoring; holdout outcomes remain masked. No signal,
production, RAG, Approved Core or predictive-maturity change occurred.
## 2026-08-16 | VEDA-EMP-MARRIAGE-010 DETERMINISM REPAIR

Independent rerun review found presentation-order nondeterminism in serialized
yoga metadata. The acquisition artifact now canonicalizes that metadata before
case hashing. Two-run artifact stability passes; no chart fact, signal doctrine,
holdout, production behavior or predictive status changed.
## 2026-08-16 | VEDA-EMP-PROGENY-010 FIRST TEN CASE PILOT

Acquired and froze ten public childbirth-event cases using public OGDB timed
birth records and documented family/event sources. Nine cases have explicit
first-child sequence evidence; one sequence-uncertain case is retained outside
the first-child subset. The immutable D1 plus Jupiter Mahadasha/Sun Antardasha
progeny signal was evaluated only after case, split, controls and scoring rules
were frozen. The ten-case sanity pilot produced primary `NO_SEPARATION` with
zero event, matched-control and base-time rates. No D7, production, PRED-M4,
RAG or Approved Core change occurred; prospective progeny remains restricted.
## 2026-08-16 | VEDA-SIGNAL-PROGENY-001-RX OUTCOME-BLIND VIABILITY AUDIT

Independently verified reachability of the frozen D1 plus Jupiter
Mahadasha/Sun Antardasha progeny signal and audited 999 outcome-blind OGDB
timed births over the fixed ages-18-through-70 interval. A positive fixture
returned `SIGNAL_PRESENT`; negative and missing-input fixtures preserved their
contract states. Subject activation was 6.4064%, but time-weighted activation
was only 0.0967%, yielding `INSUFFICIENT_PREVALENCE` and the precise empirical
classification `SIGNAL_TOO_SPARSE_TO_TEST_AT_EMP010`. The signal, source status,
PRED-M4, production, RAG and Approved Core remain unchanged; EMP-PROGENY-025
is not blindly advanced for this signal.
## 2026-08-16 | VEDA-TIMING-RESEARCH-REBASELINE-001

Completed the strategic predictive-research rebaseline after the PRIM-011 source-scope closure. Eight research lanes were evaluated with transparent ordinal ROI scoring and a negative-evidence register. Feature-level empirical analysis is the primary next lane; prospective observational research is secondary after a frozen feature contract; practitioner and hybrid work remain source inputs; RAG remains an enabler only. No useful timing primitive, composition, ML model, production rule, RAG change, Approved Core promotion or PRED-M4 upgrade occurred. `VEDA-EMP-FEATURE-001` is recommended but not started, general EMP-050 was not automatically resumed, and human validation statuses remain unchanged.
## 2026-08-16 | VEDA-EMP-FEATURE-001

Completed the first governed source-ranked feature-level empirical study. A single `VEDA_EMPIRICAL_FEATURE_REGISTRY` now records five atomic Mahadasha/D1 relationship contracts with deterministic hashes and reachability fixtures. Outcome-blind prevalence was run on the 1,000-chart POP-001 population before outcome comparison. The selected public `POSITION_START` family contained six events from three subjects; matched event/control comparisons for all prespecified features therefore remain `INSUFFICIENT_SAMPLE`. No feature was declared promising or replicated; no source status, production behavior, RAG, Approved Core or PRED-M4 state changed. The next recommendation is feature replication or a new preregistered feature family after legitimate case acquisition.
# 2026-08-16 — VEDA-EVIDENCE-REBASELINE-001

- Added research-only evidence rebaseline for statistical power, source tiers,
  date precision, longitudinal provenance and case-crossover planning.
- Corrected Wikidata P4782 governance: it is Movieplayer person ID and cannot
  be used as an Astro-Databank identifier.
- Preserved historical negative findings with bounded current-N language and
  blocked premature POSITION_END scoring.

# 2026-08-17 — VEDA-EVIDENCE-CORPUS-001

- Added feature-blind longitudinal corpus schema and deterministic feasibility
  manifest with separate birth/event provenance and source clusters.
- Screened the existing event feed: 15 subjects, 27 events, 14 DAY and 13 YEAR;
  zero Tier A/B birth records.
- Blocked confirmatory scale acquisition and preserved POSEND as legacy
  feasibility evidence.

# 2026-08-17 — VEDA-EVIDENCE-BIRTH-001

- Completed a feature-blind documentary timed-birth source-yield pilot on 13
  unique exact-day subjects and 14 event rows.
- Preserved all OGDB birth records as Tier C; Tier A/B yield was zero and no
  finite scale estimate was fabricated.
- Recommended a hybrid strategy combining documentary archival verification
  with a separately designed consented/India lane.

# 2026-08-17 — VEDA-EVIDENCE-HYBRID-001

- Confirmed the hybrid birth-evidence strategy after a fresh 40-candidate
  source-only screen yielded zero documentary Tier A/B upgrades.
- Prepared a formal provider access package, consent/privacy design and India
  evidence foundation without submitting applications or collecting data.
- Recorded external provider approval as a human-action blocker; predictive and
  production work remain locked.

# 2026-08-17 — VEDA-EVIDENCE-CONSENT-001

- Completed the synthetic-only consented longitudinal research-corpus
  foundation: 25 synthetic participants, 50 synthetic events, India coverage,
  granular versioned consent, pseudonymous exports, birth/event provenance,
  withdrawal/deletion design, access roles, security requirements and
  deterministic snapshots.
- Recruitment and real participant collection remain unauthorized. External
  legal, privacy, ethics and security review is required before activation;
  no contact, submission, production collection, astrology, prediction, ML,
  RAG, Approved Core or PRED change occurred.

# 2026-08-17 — VEDA-EVIDENCE-EXTERNAL-READINESS-001

- Prepared the external-review pack for the synthetic consent-corpus
  foundation: dated India requirements research, protocol and participant
  information/consent drafts, lifecycle and retention design, threat model,
  security readiness, incident response, export review, recruitment protocol,
  ethics package, India counsel checklist and exact activation gates.
- Refreshed the Astro-Databank prepare-only package against current provider
  instructions. No recruitment, real-data collection, public registration,
  external submission, astrology, predictions, ML, production, RAG, Approved
  Core or PRED-M4 change occurred. Final recruitment state remains
  `NOT_READY_EXTERNAL_REVIEW_REQUIRED`.

# 2026-08-17 — VEDA-EVIDENCE-ADB-SAMPLE-001

- Qualified the official Astro-Databank free C sample through its documented
  route without scraping or bypassing access controls. The immutable local
  artifact contained 6,036 observed records versus 5,866 documented, 4,975
  A/AA records, 6,023 complete chart-input records, 8,121 events and 4,777
  DAY events; the discrepancy was preserved.
- A/AA was not promoted to VEDA Tier A/B. Birth precision remained UNKNOWN
  where source metadata did not establish it, event rows remained
  `ADB_EVENT_DISCOVERY_ONLY`, and the bounded corroboration pilot found five
  exact matches plus one source conflict. Decision:
  `EXPAND_EVENT_CORROBORATION_BEFORE_SCALE`.
- Raw provider data was excluded from Git. No astrology, feature scoring,
  AI/ML training, RAG, prediction, recruitment, production or PRED-M4 change
  occurred; formal access remains unsent.
# 2026-08-17 — VEDA-EVIDENCE-ADB-PROVENANCE-R1

- Corrected the parent ADB sample’s provisional birth-precision interpretation.
- Preserved `VEDA-EVIDENCE-ADB-SAMPLE-001` history and added a superseding aggregate audit for `ctimetype`, `itimeacc`, `stimeacc`, `time_unknown`, `bdata_alt`, `datatype/@dsc`, source-note support, cross-tabs, and bounded pre-adjudication.
- Observed 511 explicit accuracy records, 341 `time_unknown` records, 31 alternative birth-data records, and 114 potential-A plus 6 potential-B deterministic pre-adjudication candidates.
- Decision: `ADB_BIRTH_PROVENANCE_ADJUDICATION`; astrology, feature scoring, ML, RAG, production, PRED-M4, Approved Core, recruitment, and new event corroboration remain locked.
# 2026-08-17 — VEDA-EVIDENCE-ADB-ADJUDICATION-001

- Adjudicated the exact frozen 120-record ADB source-note population without astrology, feature selection, ML, or event-outcome selection.
- Result: 32 verified Tier A, 77 verified Tier B, 11 unresolved; 65 verified subjects with 129 existing DAY events.
- Existing events remain `ADB_EVENT_DISCOVERY_ONLY`; no new external event corroboration was performed.
- Decision: `SCALE_ADJUDICATION_TO_BROADER_ADB_POOL`; formal access is high-value for scale, but no request was submitted.
- Raw ADB data, RAG, production, PRED-M4, Approved Core, recruitment, and consent-corpus states remain unchanged.
# 2026-08-17 — VEDA-EVIDENCE-ADB-SCALE-001

- Recomputed and froze the 4,623-record structured-documentary universe.
- Adjudicated a capped, source-cluster-stratified 400-record follow-up sample.
- Verified 5 new Tier A records and no new Tier B records; combined raw verified pool is 114, with source-diverse bound 27.
- The parent 90.83% yield is classified `IS_CLUSTER_SPECIFIC`; decision is `CONTINUE_STAGED_ADJUDICATION`.
- Existing DAY events remain discovery-only; no event corroboration expansion, astrology, features, ML, RAG, production, PRED-M4, Approved Core, or recruitment changes.

# 2026-08-18 — VEDA-CALC-SOURCE-RX-001

- Resolved the primary-source contract for Ashtakavarga at the source-audit level: BPHS Ch.66 records seven planetary targets plus Lagna, contributor-specific Rekhaprad tables, and Ch.67-69 reduction scope.
- Compared that contract with the frozen target-only BAV/SAV helpers. The mismatch is structural, not a safe constant correction; BAV/SAV remain `IMPLEMENTED_UNVALIDATED` / research-only and no production logic was changed.
- Audited D20/Vimshamsha. The current 20-part category-start route matches the inspected BPHS start signs, while the complete destination-sign mapping remains unresolved. D20 interpretation remains gated as `NOT_VALIDATED`.
- Focused source-resolution and inherited calculation tests passed. No prediction, ML, PRED-M4, RAG, Approved Core, raw ADB or empirical status changed. Evidence: `docs/current-state/calc-source-rx-001/`.
# 2026-08-19 | VEDA-MUHURTA-MVP-SOURCE-SEMANTICS-HARDENING-001

Completed the bounded Muhurta MVP source-semantics hardening activity. The
inspected primary Bṛhat Saṃhitā witness directly supports the light Nakshatra
set Ashwini/Pushya/Hasta and narrow Business Karaṇa mappings for Vanija
(trade) and Gara (houses/establishment). The source does not provide a
complete activity-specific Tithi value set or an education-specific Karaṇa
set; those rules remain `SOURCE_SEMANTICS_PARTIAL`, with Vara/Yoga and
personal Bala still unresolved. V1/V2 contracts are preserved and V3
non-production evidence contracts are deterministic. No recommendation
runtime, P032 calculation, API/UI, RAG, prediction, ML or Approved Core
change occurred. Evidence is in
`docs/current-state/muhurta-mvp-source-semantics-hardening-001/`.
# 2026-08-19 — VEDA-ADB-ACCESS-GATE-REFRESH-2026-001

- Rechecked the current official Astro-Databank/Astrodienst export policy.
- Recorded the 2026 suspension of the full export contract and ZIP, preserved
  the current C-sample route, and kept research-tool access distinct from
  bulk/export access.
- Preserved the Founder-ready package as
  `PACKAGE_READY_FOR_REOPEN_NEEDS_POLICY_REFRESH` with submission state
  `UNSENT`; no request, purchase, login, download, scraping or provider call
  occurred.
- Synchronized the POSITION_END state as
  `R2_FRAME_BLOCKED_FORMAL_ACCESS_REQUIRED` without changing its design or
  threshold. No sample loop, R2, RAG, ML, prediction, production or Approved
  Core change occurred.
- Evidence: `docs/current-state/adb-access-gate-refresh-2026-001/`.
## 2026-08-22 - VEDA-MARKET-INTRADAY-PROVIDER-ACCESS-VALIDATION-RX1

- Added provider-local Dhan TOTP authentication, secure Windows Vault token
  reuse/refresh and sanitized entitlement state.
- Corrected the installed Dhan SDK `DhanContext` construction and provider
  failure-envelope handling.
- Real Dhan authentication/profile passed; account Data API plan is inactive,
  so market-data probes remain entitlement-blocked.
- Intraday foundation is now operational with conditions; Intraday Intelligence
  is not started. No orders, fallback, RAG, ML, prediction, EMP, Jyotish or
  BEBOS behavior changed.
