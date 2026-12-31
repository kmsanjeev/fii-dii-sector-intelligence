# Engine Audit — 2026-12-30

Read-only review of every `.py` file under `engines/` (324 files; 288 non-`__init__`, ~119k lines).
Method: full static read of each file + AST/import/reference scans against `backend/`, `scripts/`, `tests/`, `daily_refresh.py`; targeted runtime checks with `py -3.11` for high-severity claims. No files were modified.

## Summary by area

| Area | Files | Wired into | Headline |
|---|---:|---|---|
| `engines/ai/knowledge` | 54 | daily RAG (legacy) + review/approval | Two parallel retrieval stacks; several "validation" harnesses are self-referential or hardcoded; Shadbala math defects |
| `engines/ai/*` (chatbot, research, orchestration, attachments, capabilities) | 62 | backend chat/research routers | SSRF/redirect gap, attachment prompt-injection via client excerpt, promotion gates partly rubber-stamp, synthetic fixtures in production service |
| Market data & core (`acquisition`, `analytics`, `backtest`, `rsi_cross`, `common`, `foundation`, `fpi`, `providers`, root `engines/*.py`) | 71 | 55-stage `daily_refresh` + backend | Raw-file mutation in equity acquisition, invalid legacy backtest metrics/look-ahead, global pandas monkey-patch, ~10 orphaned legacy engines |
| `intelligence`, `fundamentals`, `ml`, `corporate`, `management`, `briefing` | 78 | daily_refresh + backend | ML target leakage + feature-encoding drift; astrology scores feed ML; fabricated filing dates; BOM files; taxonomy split v4/v5 |
| `broker`, `execution`, `risk`, `portfolio`, `participant`, `research`, `ops`, `orchestration`, domain packs | 59 | backend routers + daily_refresh | Live Dhan order path exposed via API with no backtest gate (and broken SDK call); risk checks bypassable; credential key stored beside ciphertext; Growth XSS in OAuth callback |

Cross-cutting counts: **0 syntax/compile errors** under Python 3.11; **0 hardcoded secrets** (only public OAuth URL constants and docstring placeholders); 2 files with UTF-8 BOM (both import fine, strict UTF-8 `compile()` fails); 20 empty files (all `__init__.py` plus `engines/cache_manager.py`); 36 files >800 lines; only 2 files are unreferenced anywhere outside `engines/` (`ai/knowledge/property_governance.py`, `ai/knowledge/research_tier_corpus.py`).

## Critical / high findings (verified in source)

| # | Severity | Engine / file | Finding | Evidence |
|---|---|---|---|---|
| 1 | CRITICAL | `backend/routers/execution.py` + `engines/execution/order_manager.py` + `dhan_order_adapter.py` | Live order placement is wired to `POST /api/execution/order`; `paper_mode` is a config flag (`execution_config.json`, currently true) with **no backtest gate or `LIVE_TRADE_MODE` check**. `MODULE_REGISTRY.md` cites a non-existent `live_trader.py` gate. | `order_manager.py:184-185, 252-277`; `execution.py:93-113`; `Test-Path engines/execution/live_trader.py` = False |
| 2 | CRITICAL | `engines/execution/dhan_order_adapter.py` | Live path is broken with installed `dhanhq`: `from dhanhq import dhanhq as DhanHQ; DhanHQ(client_id, token)` — `dhanhq.dhanhq` is a module, not callable (read adapter correctly uses `DhanContext`). Status poll reads `price` as fill price. | Verified with `py -3.11` introspection (`module has DhanHQ: False`) |
| 3 | CRITICAL | `engines/acquisition/nse_equity_acquisition_engine.py` | Raw-data immutability violated: `fill_missing_isin_in_year()` rewrites raw CSV/parquet in place; `process_day()` deletes existing raw files then writes directly; `refresh_full_schema(force=True)` overwrites full raw year; caches/registries written inside raw dirs. | lines 675-734, 557-562, 589-593 |
| 4 | HIGH | `engines/backtest/backtest_engine.py`, `metrics.py` | Label Screen uses today's labels to measure past returns; Momentum enters at signal-bar close; `_price_on_or_before(exit_dt)` returns stale last close when horizon hasn't elapsed (fabricates 90/180/365d returns). Sharpe/Sortino annualise multi-day trade returns as daily; maxDD assumes sequential trades. | lines 77-108, 129-174, 183-230 |
| 5 | HIGH | `engines/ml/feature_engineering.py`, `accumulation_model.py`, `bull_run_model.py`, `forward_return_model.py` | Target leakage (label derived from features included in X), CV applied to symbol-major/bull-score-sorted rows not time, in-sample final scoring. Encoding drift confirmed against live CSVs: F&O map expects BULLISH/BEARISH but data has LONG_UNWINDING/SHORT_COVERING; rotation map lacks NEUTRAL/STRONG_ACCUMULATION/PRICE_LED/DISTRIBUTION. | verified against `data/intelligence/fno_intelligence.csv` and `sector_rotation_intelligence.csv` |
| 6 | HIGH | `engines/ai/research/platform/external_providers.py`, `security.py` | SSRF: only initial URL validated; `requests.get(allow_redirects=True)` follows redirects to private hosts without revalidation; `_is_private_host` blocks literal IPs only (no DNS resolution); response size cap applied after full body download (not streamed). | lines 238-281; security.py `_is_private_host` |
| 7 | HIGH | `engines/ai/attachments/service.py` | Client-supplied `excerpt` is trusted as `extracted_text` when `storage_key` is absent/unknown, then embedded in system prompt via `build_prompt_context`. | lines 137-153; `backend/routers/chat.py:435` |
| 8 | HIGH | `engines/ai/research/platform/service.py`, `promotion.py`, `domains/vedic_astrology/plugin.py` | Promotion gates partly rubber-stamp: P9/P10/P12 always pass, P1 treats BLOCKED as eligible; hostname-trust elevates any wisdomlib.org/archive.org URL to verified reference and clears discovery-only gate; promotion DB+FS not atomic; `_run_budget_exhausted` elapsed clock is static so `max_runtime_seconds` never trips. | service.py:1657-1808, 1367-1506, 3074-3086; plugin.py:265-316 |
| 9 | HIGH | `engines/ai/knowledge/shadbala_engine.py` | Wrong exaltation offsets (Jupiter 135 vs 105, Saturn 231 vs 201, Venus 355 vs 357), no-op Vimshopaka normalisation (all weights 1.0), swapped Venus/Jupiter legacy values, hardcoded Kala Bala 15.0, unused parameters, Saptavargaja omitted despite docstring. | UCCHA_OFFSETS, VIMSHOPAKA_WEIGHTS, calculate_kala_bala |
| 10 | HIGH | `engines/intelligence/astro_engine.py`, `kundli_engine.py`, `ml/feature_engineering.py` | Astrology signals feed ML features (`astro_score`, `kundli_score`, yoga/dasha) with no efficacy gate; raw CSVs carry BUY/HOLD/CAUTION/EXIT/AVOID (`kundli_signals.csv`: 1,091 BUY of 2,470); API wrappers only relabel at presentation. | daily_refresh stages AF/KU; verified value counts |
| 11 | HIGH | `engines/broker/mcp_broker.py` | Groww OAuth localhost callback reflects unsanitized error text into HTML (reflected XSS on 127.0.0.1:52155, listener stays alive); dynamic provider allowlist uses name regex missing "conversion"; key file stored next to ciphertext; `chmod 0o600` no-op on Windows. | lines 1270-1328, 313-321, 717-742 |
| 12 | HIGH | `engines/execution/order_manager.py`, `risk_engine.py` | Risk bypasses: `portfolio_value<=0` returns PASS (default 0.0); `holdings_by_sector={}` and `cash_available=portfolio_value*0.9` hardcoded; qty/action unvalidated (negative qty accepted); `_place_dhan` dereferences creds before None check; paper fills at 0.0 if LTP missing. | order_manager.py:184-203, 343; risk_engine.py:92-93 |
| 13 | HIGH | `engines/common/config.py`, `pg_datasets.py` | Import-time side effects: creates ~50 directories and installs a process-wide pandas monkey-patch (`read_csv`, `read_parquet`, `to_csv`, `to_parquet`) whenever `DATABASE_URL` is set; writes synchronously re-sync full tables (DROP/CREATE/COPY); failures only logged; imports swallow bridge-install errors. | config.py:400-417; pg_datasets.py:599-666 |
| 14 | HIGH | `engines/fundamentals/financial_results_engine.py`, `extended_financials_engine.py` | Fabricated/estimated data presented as real: missing filing_date fabricated as `date_end + 45d`; yfinance rows use estimated +45d filing date; yfinance balance-sheet values blended into output without provenance; stale hardcoded FY windows. | `_repair_filing_date`; extended engine fallback |
| 15 | HIGH | `engines/intelligence/announcement_intelligence_engine.py` | `DISTRESS` scored **+15** and summed into positive `score_30d`; EQ filter documented but never applied; date slicing without normalisation. | score map / `_parse_rows` |
| 16 | HIGH | `engines/intelligence/theme_momentum_engine.py`, `theme_intelligence_engine.py`, `theme_tagging_engine.py`, `purity_engine.py` | Orphaned theme pipeline; `DataFrame.append` removed in pandas 2.x breaks when >8 themes; unsourced macro numeric claims hardcoded in theme metadata; v4-only classification; purity engine non-idempotent (compounds boosts). | theme_momentum_engine.py:205; theme_intelligence_engine.py metadata |
| 17 | HIGH | `engines/intelligence/technical_engine.py`, `key_levels_engine.py` | Stale symbols keep older close but are stamped latest `as_of_date`; `_period_ohlc` drops the last complete resample bucket (weekly/monthly levels one period stale); ATR fallback silently 2% of price. | technical_engine as_of; key_levels `_period_ohlc` |
| 18 | HIGH | `engines/intelligence/insider_trade_engine.py`, `trade_conviction_engine.py` | Insider window mislabelled: 90-day sums exported as `*_30d`; trade conviction branches check labels that producers no longer emit (EXPENSIVE vs EXPENSIVE_OR_WEAK; EARLY_ROTATION only vs actual NEUTRAL/STRONG_ACCUMULATION/PRICE_LED/DISTRIBUTION). | verified against live outputs |
| 19 | HIGH | `engines/common/guardrails.py`, `llm_client.py` | `VALID_SERIES={"EQ"}` conflicts with `config.HISTORY_SERIES={"EQ","RR","IV"}`; guardrails used mainly by tests, not enforced by engines; logger has no rotation (unbounded logs). | guardrails.py:178; logger.py |
| 20 | MEDIUM | `engines/ops/backup_runner.py` | Forwards unvalidated `sys.argv[1]` as `-Target` to `backup.ps1` (robocopy `/MIR` deletion-capable) via data_ops runner; no allowlist. | lines 25-30 |
| 21 | MEDIUM | `engines/ai/research/platform/store.py`, `review_service.py` | `next_id` read-modify-write and Postgres lease acquire are racy; review approval read-modify-write of approved JSONL has no lock; concurrent approvals can lose updates. | store.py:336-346, 1053-1073; review_service |
| 22 | MEDIUM | `engines/education/m001_*`, `engines/marriage/m001_*` | `ROOT = parents[3]` points above repo (`D:\Projects`), so standalone runs scan wrong tree and write docs outside repo; tests mask by passing tmp_path. | line 19 in both |
| 23 | MEDIUM | `engines/common/filesystem.py` | `backup_file()` does `path.replace(path.with_suffix(".bak"))` — moves original away and overwrites any existing `.bak`; dead code. | filesystem.py |
| 24 | MEDIUM | `engines/career/veda_p021_engine.py` | Hardcoded fabricated timestamp `_TS="2026-08-14T00:00:00Z"` on every profile; imports from `fetchers/`; reads v4 classification; `load_validated_profiles()` writes on read. | lines 20-21, 720-723 |

## Per-engine findings — market data & core (71 files)

| File | Purpose | Wired? | Health | Key findings |
|---|---|---|---|---|
| `engines/auto_classification_engine_v2.py` | Keyword + NSE-industry classifier | no | LEGACY/RISK | 41-sector map conflicts with canonical 27-sector v5; non-atomic writes; no schema validation |
| `engines/bhavcopy_import_engine.py` | Indexes legacy bhavcopy CSVs | no | LEGACY/RISK | Hardcoded `D:\Projects\NSE Data`; writes reports into raw bhavcopy parent dir; legacy layout mismatch |
| `engines/cache_manager.py` | none | no | STUB | 0-byte dead file |
| `engines/classification_engine.py` | Coverage reporter over classification | no | LEGACY | Expects old `SECTOR_NAME`; legacy report path; div-by-zero; superseded by v4/v5 |
| `engines/equity_master_engine.py` | Fetch NSE equity master | yes (daily_refresh) | OK/RISK | Non-atomic overwrite of raw master CSV; fills missing columns with None; `IS_ACTIVE` always True |
| `engines/index_intelligence_engine_v1_backup.py` | Old index momentum engine | no | DUPLICATE | Backup in production tree; hardcoded dated filename |
| `engines/index_intelligence_engine.py` | V1.1 index momentum/rotation | no | OK/RISK | `fillna(0.0)` masks missing returns as zero; uncalibrated weights; non-atomic; orphaned |
| `engines/index_snapshot_engine.py` | Append index strength snapshot | no | LEGACY/RISK | Never creates HISTORY_DIR -> FileNotFoundError; rewrites growing CSV non-atomically |
| `engines/index_taxonomy_engine.py` | Keyword index taxonomy | no | LEGACY/RISK | Never creates REPORT_DIR; fragile ordered substring rules; non-atomic |
| `engines/sector_leadership_persistence_engine.py` | Leadership persistence scores | no | OK/LEGACY | Heuristic 50/30/20; depends on unwired/broken snapshot engine; non-atomic |
| `engines/transit_gochar.py` | Vedic transit snapshot | yes (backend gochar) | OK | Uses private KundliEngine internals; `_aspect_relation` mislabels no-aspect as separating; heavy ephemeris loops; non-atomic parquet |
| `engines/acquisition/delivery_history_engine.py` | Delivery history backfill | tests only | OK/RISK | `main()` always returns 0; `force=True` overwrites existing files; not scheduled |
| `engines/acquisition/nse_corporate_actions_acquisition_engine.py` | Corporate actions + derived factors | yes | OK/RISK | Non-atomic master/derived writes; logs `new_records=total fetched` (fabricated new count); no rate limit between years; bonus regex takes first a:b |
| `engines/acquisition/nse_equity_acquisition_engine.py` | Equity bhavcopy downloader | yes | RISK | Mutates raw files (ISIN fill, corrupt delete, force replace); caches in raw dirs; `on_bad_lines=skip`; `freq="B"` in legacy path |
| `engines/acquisition/nse_fno_acquisition_engine.py` | F&O bhavcopy downloader | yes | OK | Recovery queue constant never written; deletes corrupt raw then re-downloads; filename diverges from documented convention; otherwise solid |
| `engines/acquisition/stock_history_builder.py` | Per-symbol OHLCV parquet cache | yes | OK | Reads adjusted not raw; atomic; CA lookup stale in long process; manifest not updated when no new symbols; PG sync per symbol |
| `engines/foundation/nse_constituents_engine_v1.py` | Download index constituents | no | LEGACY/RISK | `_normalize()` raises on zero-EQ index aborting whole run; hardcoded 30 indices; writes into raw indices dir |
| `engines/foundation/symbol_change_engine.py` | Symbol-change history + resolver | yes | OK | Re-reads full CSV per `resolve_current_symbol()` call (hot in backtest loops); cycle guard good |
| `engines/fpi/fpi_sector_signal_engine.py` | Rolling FPI sector signals | yes | OK | Doc says 52-fortnight lookback but window=26; thresholds heuristic; atomic |
| `engines/fpi/sector_fpi_engine.py` | NSDL/CDSL/SEBI FPI scrape | tests + checkpoints | OK | Robust WAF/encoding handling; positional column formula fragile; not in daily_refresh (only signal engine is) |
| `engines/providers/dhan_auth.py` | Keyring TOTP Dhan auth | yes | OK/RISK | PIN + TOTP sent as URL query params (proxy/log exposure); good fail-closed keyring design |
| `engines/providers/fabric.py` | Provider metadata/resolver | yes | OK | Pure; 15-18 positional args brittle; tie-break undocumented |
| `engines/analytics/classification_refresh_engine.py` | Build classification v5 | tests + docs | OK/RISK | Depends on private nselib internals; overwrites raw `nifty_50_constituents.csv`; silently drops new fields |
| `engines/analytics/enhanced_rrg_engine.py` | EMA RRG metrics | tests only | OK | No-lookahead documented/implemented; not wired |
| `engines/analytics/heatmap_engine.py` | EOD heatmap snapshot | yes | OK | Reads raw read-only; atomic; reconciliation checkpoints; heuristic proxies labelled |
| `engines/analytics/max_pain_gex_engine.py` | Options max pain | tests only | OK/LEGACY | Name promises GEX but only max pain exists; unwired |
| `engines/analytics/price_adjustment_engine.py` | Split/bonus back-adjustment | yes | OK/RISK | Reads raw read-only (good); adjusted CSV/parquet writes non-atomic; `--full` rmtree destroys sanity dir; mtime-based incremental skip |
| `engines/backtest/backtest_engine.py` | 3-strategy backtest | yes (backend) | RISK | Look-ahead label screen, same-bar momentum entry, stale exit prices for unelapsed horizons |
| `engines/backtest/intraday_futures_backtest.py` | ORB+VWAP futures backtest | yes | OK/RISK | Conservative next-bar/stop-first; `_simulate_trade()` dead duplicate of inline loop |
| `engines/backtest/intraday_store.py` | Parquet intraday store | yes | OK | Atomic; schema/OHLC validation; rel-volume uses prior sessions only |
| `engines/backtest/metrics.py` | Trade metrics | yes | RISK | Invalid annualisation for multi-day overlapping trades; maxDD assumes sequential; no fees/slippage |
| `engines/backtest/orb_selection_backtest.py` | Selection-first ORB | yes (scripts) | OK/RISK | No lookahead; duplicates much of intraday_futures_backtest; OI fails closed |
| `engines/backtest/rsi_cross_breakout_strategy.py` | RSI cross + breakout dry run | yes (scripts) | OK/RISK | Entry-bar gap-through stop fills at stop price (optimistic); suspect-event window uses exit date |
| `engines/backtest/rsi_cross_strategy.py` | Core RSI cross simulator | yes | OK/RISK | Uses first trade's fee for all trades; cash short has no borrow cost; otherwise conservative |
| `engines/backtest/walkforward.py` | Walk-forward folds | yes | OK | Clean train-only selection + OOS gating; thresholds hardcoded |
| `engines/backtest/weekly_extremes_strategy.py` | Weekly 52W extremes | yes (scripts) | RISK | `extreme_lag_weeks`/`extreme_window_weeks` silently ignored unless `require_rsi_cross=True`; entry-bar stop omitted |
| `engines/backtest/weekly_rsi_portfolio.py` | Weekly RSI portfolio validation | yes | OK/RISK | No lookahead; short cash equity without borrow cost; filters non-positive equity silently |
| `engines/common/astrology_safety.py` | Relabel astrology as non-actionable | yes | OK | Clean presentation wrapper |
| `engines/common/astronomy_policy.py` | Enforce Swiss Ephemeris | yes | OK | Fails on unauthorised fallback; clean |
| `engines/common/config.py` | Central paths/env | yes | OK/RISK | Import-time dir creation + pandas monkey-patch install; broad surface |
| `engines/common/constants.py` | Two enum dicts | no | LEGACY | 2 lines, unused; references AUTO_V2/V3 while v5 is canonical |
| `engines/common/data_checkpoints.py` | Live parity/schema checkpoints | yes (tests/heatmap) | OK | Read-only, PASS/WARN/FAIL, atomic |
| `engines/common/filesystem.py` | Tiny CSV/path helpers | no | LEGACY/RISK | `backup_file()` moves original away to .bak; non-atomic write; swallows errors |
| `engines/common/guardrails.py` | 55-rule guardrail utilities | tests | OK | Broad coverage but mostly not enforced in engines; non-atomic helpers; `VALID_SERIES={"EQ"}` inconsistent |
| `engines/common/holiday_engine.py` | NSE holiday/special sessions | yes | OK/RISK | Swallows update failures; skips refresh if current year exists (misses revisions); non-atomic |
| `engines/common/llm_client.py` | Multi-provider LLM fallback | yes | OK | Keys via env only; cooldown/rotation sensible; docstring has placeholder key examples only |
| `engines/common/logger.py` | File logger | yes | OK/RISK | No rotation (unbounded logs); handler-dedup can skip file handler |
| `engines/common/nse_client.py` | Requests retry GET | yes | OK/RISK | Fixed delay, no backoff; returns None after final failure |
| `engines/common/nselib_compat.py` | Disable Brotli header | yes | OK | Global requests header monkey-patch, documented/idempotent |
| `engines/common/pg_datasets.py` | PG mirror + pandas interception | yes | RISK | Global monkey-patch; full-table DROP/CREATE/COPY write-through; reads for some dirs served from PG (dual-source risk) |
| `engines/common/pg_market.py` | `market` schema DDL | yes (schema script) | OK | Parameterised partition names; schema-only; solid |
| `engines/common/pg_stock_history.py` | `core.stock_history` mirror | yes | OK/RISK | DROP+RENAME rebuild has brief unavailability; unbounded catalog cache; per-symbol tx good |
| `engines/common/progress.py` | Pipe-safe tqdm | yes | OK | Simple |
| `engines/common/recovery.py` | 3 file helpers | no | LEGACY | Dead code |
| `engines/common/registry.py` | Append engine run records | no | LEGACY | Dead; non-atomic RMW |
| `engines/common/repository_inventory.py` | Bounded file iterator | yes (tests/inventories) | OK | Clean deterministic |
| `engines/common/run_progress.py` | Progress JSON markers | yes | OK | Dependency-free, allow-listed keys |
| `engines/common/validators.py` | Tiny validators | yes (career/stub) | OK/LEGACY | Minimal; docs drift (mentions non-existent validate_schema) |
| `engines/rsi_cross/__init__.py` | Package marker | yes | OK | — |
| `engines/rsi_cross/builder.py` | Build RSI Cross DuckDB/PG store | yes | OK | Good incremental/reconciliation; still defaults to classification v4 |
| `engines/rsi_cross/cash_loader.py` | Read-only cash loaders | yes | OK | Reconstructs missing O/H/L from close (documented fallback) |
| `engines/rsi_cross/futures_builder.py` | Continuous stock futures builder | yes | OK | Robust dual-schema parsing, CA back-adjust, ratio roll, suspicious-drop detection |
| `engines/rsi_cross/indicators.py` | RSI/MA indicators + SVG | yes | OK | Pure; SVG labels escaped; resample duplicated in nse_mcp |
| `engines/rsi_cross/nifty.py` | Nifty cache + SMA200 regime | yes | OK | Official NSE only, atomic cache + provenance |
| `engines/rsi_cross/nse_mcp.py` | NSE public MCP live/EOD | yes | OK/RISK | Live partial bar replaces same-day EOD bar; fabricates missing O/H/L from LTP; duplicate screener logic; monolithic |
| `engines/rsi_cross/saved_screens.py` | Per-user saved screens | yes | OK | Parameterised, validated |
| `engines/rsi_cross/service.py` | Screener/dashboard service | yes | OK | Hardcoded placeholder saved_cards/saved_total; sort tie-break flips with reverse |
| `engines/rsi_cross/store.py` | DuckDB/PG store | yes | OK | Thorough table validation, atomic replace, PG TRUNCATE+COPY tx |
| `engines/backtest/__init__.py` | Package marker | n/a | STUB | 0 bytes |
| `engines/fpi/__init__.py` | Package marker | n/a | STUB | 0 bytes |
| `engines/providers/__init__.py` | Re-exports provider fabric | yes | OK | Thin re-export |

## Per-engine findings — intelligence, fundamentals, ML, corporate, management, briefing (78 files)

| File | Purpose | Wired? | Health | Key findings |
|---|---|---|---|---|
| `engines/briefing/__init__.py` | Package marker | yes | OK | — |
| `engines/briefing/dmb_engine.py` | 24-section Daily Market Brief + LLM + Telegram | yes | RISK | Events reads `event_type`/`purpose` but calendar emits `purpose_type` -> blank labels; no staleness check; LLM prompt asks for actionable stance with disclaimer only at end |
| `engines/briefing/global_snapshot_engine.py` | yfinance global snapshot | yes | OK | Batch fetch; UNAVAILABLE/PARTIAL states; no timeout/provenance |
| `engines/briefing/index_options_engine.py` | Index PCR/max-pain/OI walls | yes | OK | `NaN or 0` truthy -> futures_read can wrongly become FLAT; lexicographic file sort |
| `engines/briefing/market_breadth_engine.py` | Breadth + index technicals | yes | OK | RSI returns NaN when loss=0; raw YYYYMMDD as_of; no yfinance timeout |
| `engines/corporate/__init__.py` | Package marker | yes | OK | — |
| `engines/corporate/announcement_intelligence_engine.py` | Announcement download/classify | yes | RISK | DISTRESS scored +15 into positive score_30d; EQ filter never applied; raw date slice; own session |
| `engines/corporate/block_bulk_deal_engine.py` | Block/bulk deal signals | yes | OK | 30D anchored to max deal date not today; zero-division risk in pairing; recovery write non-atomic |
| `engines/corporate/corporate_action_intelligence_engine.py` | Corporate action scoring | yes | OK | Reads v4 classification; dividend regex can capture face value; heuristic weights |
| `engines/corporate/corporate_event_calendar_engine.py` | Event calendar/catalysts | yes | OK | Reads v4; positional column rename fragile; local timezone "today" |
| `engines/fundamentals/altman_zscore_em_engine.py` | Altman EM Z-score | tests only | OK | Pure, validated; unwired |
| `engines/fundamentals/ca_adjust.py` | Bonus/split basis helpers | yes | OK | Filing-date not forwarded in two helpers; mtime cache |
| `engines/fundamentals/classification_engine_v4.py` | Legacy v4 classifier | no | LEGACY | Superseded by v5; symbol override overrides all sectors; review queue assumes missing column; hardcoded paths |
| `engines/fundamentals/company_fundamentals_master_engine.py` | Company master builder | no | RISK | Renames classification THEME -> industry_nse (semantic corruption); placeholder business profile; resets holdings every run; v4 |
| `engines/fundamentals/company_name_mapping_engine.py` | NSE/BSE <-> Screener name mapping | no | RISK | Reads non-existent `COMPANY_NAME` column (always empty); collision setdefault false 100 scores; import-time mkdir; non-atomic |
| `engines/fundamentals/extended_financials_engine.py` | OPM/ROCE/BV/CAGR from filings | yes | RISK | 1,053 lines; stale hardcoded FY windows; yfinance fallback blended without provenance; basis selection diverges; CAGR mixes quarters |
| `engines/fundamentals/financial_results_engine.py` | Quarterly results acquisition | yes | RISK | UTF-8 BOM; 1,165 lines; fabricates filing_date = date_end+45d (PIT/look-ahead risk); XBRL threads no rate limit; hardcoded out-of-scope list |
| `engines/fundamentals/industry_master_engine.py` | Majority-vote industry master | no | OK | Unwired; input industry_nse corrupted upstream; rewrite without empty guard |
| `engines/fundamentals/integrated_filings.py` | NSE integrated XBRL fetch/parse | yes (transitive) | OK | 862 lines; heavy heuristic tag reconciliation (high regression surface); threads without rate limit; good cache/provenance |
| `engines/fundamentals/piotroski_fscore_engine.py` | Piotroski F-score | tests only | OK | Pure, validated; unwired |
| `engines/fundamentals/screener_classification_engine.py` | Legacy v3 classifier | no | LEGACY | Superseded; non-atomic; dead |
| `engines/fundamentals/security_master_engine_v2.py` | NSE<->BSE matcher v2 | no | LEGACY | Docs call it canonical but nothing calls it; O(NxM) fuzzy rerun; non-atomic; glob misses lowercase |
| `engines/fundamentals/security_master_engine.py` | NSE<->BSE matcher v1 | no | LEGACY | Superseded; unused ISIN lookup; duplicate of v2 |
| `engines/fundamentals/shareholding_engine.py` | SHP XBRL + Screener fallback | yes | RISK | 1,006 lines; concurrent XML no rate limit; scraping dependency; rewrites fundamentals master in place |
| `engines/fundamentals/theme_master_engine.py` | Theme->sector map from filenames | no | LEGACY | Non-canonical sectors; hardcoded paths; div-by-zero; unused |
| `engines/fundamentals/valuation_engine.py` | TTM valuation scores | yes | RISK | 825 lines; stale cached close no staleness guard; yfinance values without provenance; `eps_q` unadjusted vs adjusted TTM; dead code |
| `engines/intelligence/agm_intelligence_engine.py` | AGM/EGM event cards | yes | RISK | Hardcoded governance_risk=LOW, score=70, sentiment=NEUTRAL etc. on every card; stale output retained |
| `engines/intelligence/astro_engine.py` | Planetary positions -> sector astro scores | yes | RISK | Emits BUY/HOLD/CAUTION/EXIT/AVOID raw; UTC not IST; dead `_compute_rahu`; eclipse mixes frames; waxing ignored/wrong; sector keys non-canonical; dead WEAK state |
| `engines/intelligence/bull_run_probability_engine.py` | 5-factor bull-run score | yes | OK | Atomic/empty guards; missing inputs neutral 50; docs stale |
| `engines/intelligence/concall_signal_engine.py` | LLM concall classification | yes | RISK | External LLM egress; cache slices unordered set (arbitrary eviction, reprocessing); cache saved before CSV write |
| `engines/intelligence/consensus_engine.py` | Multi-signal consensus | yes | OK | Missing filled 50; deal percentile only over deal-covered subset |
| `engines/intelligence/education_evidence_aggregation.py` | P023 evidence aggregator | tests only | RISK | Reproduced `TypeError` comparing list > int when blocked+supporting evidence; conflict detection order-dependent |
| `engines/intelligence/education_synthesis_engine.py` | P023 synthesis | tests only | STUB | Placeholder evidence; hardcoded `EDU_test` output |
| `engines/intelligence/fno_engine.py` | F&O intelligence stage | yes | OK | Thin wrapper; PCR labelled UNINTERPRETED/descriptive; atomic |
| `engines/intelligence/gann_engine.py` | Gann Square-of-9 etc. | yes | RISK | Default factor 1.0 makes planetary price lines meaningless; convergence condition drops most prices; fan ignores scale; raw API endpoints without disclaimer |
| `engines/intelligence/health_evidence_aggregation.py` | P026 aggregator | tests only | RISK | Reproduced: BLOCKED + supporting returns confidence HIGH |
| `engines/intelligence/health_synthesis_engine.py` | P026 synthesis | tests only | OK | Medical boundary explicit; `record_outcome` compares to mode state (meaningless) |
| `engines/intelligence/index_intelligence_engine_v2.py` | Index intelligence V2 | no | STUB | 80-line stub; duplicate of root engine |
| `engines/intelligence/insider_trade_engine.py` | NSE PIT insider signals | yes | RISK | 90-day sums exported as `*_30d` (mislabelled); `_parse_value` returns 0.0 on bad values; own session |
| `engines/intelligence/jyotisha_runtime.py` | Jyotisha runtime adapter | yes | RISK | 996 lines; unknown birth time silently 06:00; fixed TZ offsets; chart_id includes random UUID; status says validated with conditions |
| `engines/intelligence/key_levels_engine.py` | S/R confluence levels | yes | OK | `_period_ohlc` drops last complete bucket (stale weekly/monthly); ATR fallback 2% silently |
| `engines/intelligence/kundli_engine.py` | Vedic natal charts + financial score | yes | RISK | 1,288 lines; emits BUY/HOLD/CAUTION/EXIT/AVOID from listing chart with assumed 10:00; `is_daytime` always true; day_lord=lagna lord; stale JD snapshot; Neecha-Bhanga %6 misses; approximated vargas |
| `engines/intelligence/kundli_interpretator.py` | Rule+LLM kundli narrative | yes | RISK | STRONG_BUY..AVOID labels depend on caller wrapper; `_dasha_outlook` uses first 4 from birth not next transitions; overrides engine score |
| `engines/intelligence/leadership_persistence_engine_v2.py` | Leadership persistence V2 | no | STUB | 30-line stub; duplicate of root engine |
| `engines/intelligence/marriage_evidence_aggregation.py` | P024 aggregator | tests only | OK | Explicit conflict preservation; duplicates generic pattern |
| `engines/intelligence/marriage_synthesis_engine.py` | P024 synthesis | tests + script | RISK | Hardcoded citation-like source/passage IDs; `record_outcome` mode bug |
| `engines/intelligence/news_sentiment_engine.py` | RSS + LLM news sentiment | yes | RISK | LLM symbols not validated against master (hallucinated tickers); parse failure -> today (PIT skew); feedparser no timeout; unordered seen-set slice |
| `engines/intelligence/p027_synthesis.py` | P027 evidence synthesis | tests/p028 | OK | Deterministic lineage/contradiction; compare_charts intentional placeholder |
| `engines/intelligence/p028_compatibility.py` | P028 compatibility | tests only | OK | No magic score; validates ownership; empty vulnerability strings |
| `engines/intelligence/p028r1_traditional.py` | Ashtakoota table | tests only | RISK | Simplified/unverified scoring (YONI mapping missing, binary Bhakoot); self-labelled research candidate |
| `engines/intelligence/price_momentum_engine.py` | Price momentum/percentile | yes | OK | Calendar-day lookbacks documented; vol_ratio>50 -> NaN; v5 with v4 fallback |
| `engines/intelligence/progeny_evidence_aggregation.py` | P025 aggregator | tests only | RISK | Same HIGH-confidence-when-blocked bug; duplicated code |
| `engines/intelligence/progeny_synthesis_engine.py` | P025 synthesis | tests only | OK | Explicit fertility boundary; mode-state record_outcome bug |
| `engines/intelligence/property_synthesis_engine.py` | P029 property synthesis | tests only | RISK | Reproduced AttributeError on `expenditure`/`debt` benchmark cases; undeclared residence states |
| `engines/intelligence/purity_engine.py` | Theme purity boosts | no | RISK | Non-idempotent (compounds boosts); mutates theme_tagging in place; unwired |
| `engines/intelligence/spirituality_dharma_synthesis_engine.py` | P031 synthesis | tests only | OK | Strong boundary notes; test-covered |
| `engines/intelligence/technical_engine.py` | RSI/MACD/ATR/BB/OBV/ADX | yes | RISK | Stale symbols stamped latest as_of_date; RSI None when loss=0; hardcoded adjusted dir; atomic |
| `engines/intelligence/theme_intelligence_engine.py` | 50 theme scores | no (theme_momentum only) | RISK | 842 lines mostly hardcoded unsourced macro numeric claims; stale v4; orphaned |
| `engines/intelligence/theme_momentum_engine.py` | Theme deltas/phase alerts | no | RISK | `DataFrame.append` removed in pandas 2.x; raw HTML Telegram; depends on orphan; unwired |
| `engines/intelligence/theme_tagging_engine.py` | Multi-theme tagging | no | RISK | v4 classification; O(N^2) scan; greedy tagging with purity 1.0; unscheduled |
| `engines/intelligence/trade_conviction_engine.py` | 7-factor conviction score | yes | RISK | Label drift vs producers (EXPENSIVE vs EXPENSIVE_OR_WEAK; rotation branches miss current labels); score saturation; no empty guard |
| `engines/intelligence/travel_relocation_synthesis_engine.py` | P030 synthesis | tests only | OK | Explicit legal/immigration boundary; test-covered |
| `engines/intelligence/trend_intelligence_engine.py` | Google Trends scores | no | RISK | Unofficial pytrends scraping; missing keywords -> 0.0 real-looking; unbounded cache; nondeterministic set order; unused |
| `engines/intelligence/watchlist_metrics_engine.py` | RVOL/RS/delivery metrics | yes | OK | Calendar walk slow around holidays; legacy index_momentum dependency |
| `engines/intelligence/wealth_evidence_aggregation.py` | P022 evidence framework | no | RISK | Framework only, no evidence generation; duplicates others; Unicode checkmark print |
| `engines/intelligence/wealth_synthesis_engine.py` | P022 synthesis | tests only | STUB | Ignores chart, returns fixed shadow object; Unicode checkmark print |
| `engines/management/__init__.py` | Package marker | yes | OK | — |
| `engines/management/announcement_fetcher.py` | Legacy announcement fetch | no | LEGACY | Duplicates corporate engine with older logic; claims rate limiting not implemented; dedupe loses same-day filings |
| `engines/management/holding_trend_engine.py` | QoQ holding deltas | yes | OK | Consecutive-quarter gate, official-over-screener dedupe, 8Q cap; as_of is run date |
| `engines/management/management_sentiment_engine.py` | Management score | yes | RISK | `if ai` treats legitimate 0 as missing; parses first token only; bounded/atomic |
| `engines/ml/__init__.py` | Package marker | yes | OK | — |
| `engines/ml/accumulation_model.py` | XGBoost accumulation model | via ml_scorer | RISK | Circular target; TimeSeriesSplit on cross-sectional bull-score-ordered rows; scored in-sample |
| `engines/ml/bull_run_model.py` | LightGBM+XGBoost bull-run ensemble | via ml_scorer | RISK | No CV; in-sample scoring; class-count mapping can misalign probabilities; circular label |
| `engines/ml/feature_engineering.py` | ~100-col feature matrix | yes | RISK | 1,016 lines; includes target label/label_enc; includes astro/kundli features; encoding maps drifted from producers (verified); date.today windows |
| `engines/ml/forward_return_model.py` | Forward-return XGBoost | no (CSV read) | RISK | Fake temporal CV (symbol-major rows); train/serve vol_ratio skew; 790 vs 300 history |
| `engines/ml/label_generator.py` | Forward-return labels | no (cross-ref) | RISK | Point-in-time labels correct but symbol-major ordering breaks downstream CV; no EQ/universe filter; hard talib |
| `engines/ml/ml_scorer.py` | Daily inference | yes | OK | Clean orchestration; silently writes base cols when models missing; depends on leaky models |
| `engines/ml/technical_feature_engine.py` | TA-Lib pattern features | no | RISK | High/low independently reindexed/dropna then positionally truncated -> date shift; `bb_squeeze` is bandwidth %; unscheduled |

## Per-engine findings — broker, execution, risk, portfolio, participant, research, ops, orchestration, domain packs (59 files)

| File | Purpose | Wired? | Health | Key findings |
|---|---|---|---|---|
| `engines/broker/__init__.py` | Package marker | yes | OK | — |
| `engines/broker/base.py` | Read-only broker adapter ABC | yes | OK | Read contracts only; no order methods |
| `engines/broker/csv_adapter.py` | Broker CSV import | yes | OK | `get_positions()` returns []; exchange forced NSE; action defaults BUY; silent skips |
| `engines/broker/dhan_adapter.py` | Legacy Dhan read adapter | yes (fallback) | LEGACY | Constructor uses DhanContext (correct); only fallback when no MCP/API broker |
| `engines/broker/hdfc_futures.py` | HDFC Sky futures candles/OI | yes | OK | Read-only allowlist; cached master TTL/atomic; no order capability |
| `engines/broker/mcp_broker.py` | 8-broker MCP OAuth + read-only guards | yes | RISK | Order tools blocked (good); tokens Fernet-encrypted; Groww callback XSS; regex allowlist gap ("conversion"); stale EOD/cost-basis LTP fallbacks; bad dates -> today; key beside ciphertext; heuristic parsing |
| `engines/broker/mcp_intraday.py` | Intraday candles via MCP | yes | OK | Single guarded read-only path; validation + IST offsets |
| `engines/broker/rest_brokers.py` | Angel/ICICI/Paytm/Delta REST read | yes | RISK | No order calls, but stores ICICI secret_key and Delta api_secret (may carry trading permission); auth failure not marked reauth; trade history stub []; duplicates MCP helpers |
| `engines/broker/sync_engine.py` | Broker sync + credential Fernet | yes | RISK | Local key file beside ciphertext, chmod no-op Windows; positions failure overwrites snapshot with []; trade dedupe key excludes order_id |
| `engines/execution/__init__.py` | Package marker | yes | OK | — |
| `engines/execution/dhan_order_adapter.py` | Write-capable Dhan order adapter | yes | RISK | Real place/cancel; **broken constructor** (`dhanhq` module called); status poll reads price as fill; no qty/side validation |
| `engines/execution/order_manager.py` | Paper/live order lifecycle | yes | RISK | Live path gated only by config flag, no backtest gate; risk bypasses (holdings_by_sector {}, cash=90%, portfolio 0 -> PASS); no input validation; creds None deref; paper fills at 0.0; instant FILLED hides duplicates |
| `engines/execution/order_slicer.py` | ADV check + TWAP plan | yes | OK | Plan only; clean |
| `engines/execution/risk_engine.py` | Pre-trade config/checks | yes | RISK | Default portfolio_value 0 -> all % checks pass; save_config logs full config; no qty/side validation |
| `engines/execution/signal_recommender.py` | Sized BUY/SELL recommendations | yes | OK | 60/40 blend; missing ML -> 0; no sector/cash sizing; EOD close |
| `engines/execution/tca_engine.py` | Slippage/TCA | yes | OK | Honest benchmark labels; atomic; dedupe |
| `engines/risk/__init__.py` | Package marker | yes | OK | — |
| `engines/risk/factor_model_engine.py` | Barra-lite factor model | yes | OK | Documented static exposures/survivorship; atomic |
| `engines/risk/monte_carlo_engine.py` | 100k-path MC VaR/ES | yes | OK | Deterministic antithetic seeding; Cholesky+jitter; drops gaps |
| `engines/risk/multi_factor_risk_adapter.py` | Legacy->stateless adapter | tests only | LEGACY | Pure wrapper; no production consumer |
| `engines/risk/multi_factor_risk_engine.py` | Pure factor/risk math | tests only | OK | No I/O; validates PSD/dims; not wired to API |
| `engines/risk/portfolio_risk_engine.py` | Portfolio VaR/ES/component risk | yes | OK | Returns None when insufficient; equal-weight NIFTY proxy documented |
| `engines/risk/risk_engine_mode.py` | Runtime mode legacy/shadow/stateless | yes | OK | Safe default legacy; backend fails closed 503 on non-legacy |
| `engines/risk/risk_reconciliation.py` | Legacy vs stateless compare | tests only | LEGACY | Pure; dead in production |
| `engines/risk/stress_test_engine.py` | Historical/hypothetical stress | yes | OK | Explicit fallback basis; survivorship documented; min-universe gate |
| `engines/portfolio/__init__.py` | Package marker | yes | OK | — |
| `engines/portfolio/portfolio_engine.py` | Ledger -> positions + overlay | yes | OK/RISK | EOD close labelled LTP; add_transaction no duplicate/oversell validation; `load_intelligence()` rebuilds on read |
| `engines/participant/__init__.py` | Package marker | yes | OK | — |
| `engines/participant/institutional_contract.py` | Deterministic flow contract | yes | OK | Preserves None; explicit evidence quality; pure |
| `engines/participant/participant_acquisition_engine.py` | F&O/cash participant fetch | yes | RISK | Hardcoded ROOT/data paths; missing floats -> 0.0; "nse"/"available" exceptions treated as holiday; recovery queue overwritten; Unicode logs |
| `engines/participant/participant_flow_engine.py` | Flow metrics/z-scores | yes | RISK | Hardcoded paths; Unicode arrows/em-dash in prints/logs; full rebuild |
| `engines/participant/participant_intelligence_engine.py` | Conviction/divergence/regime | yes | RISK | Hardcoded path; Unicode prints |
| `engines/participant/sector_capital_flow_engine.py` | Market flow -> 29 sectors | yes | OK/RISK | Zero-fills missing sector attribution while others NaN; turnover proxy (close x vol); filename parsing fragile |
| `engines/participant/sector_flow_score_engine.py` | Rolling 5/20/60D sector scores | yes | OK | Deterministic rebuild; atomic; no fillna |
| `engines/participant/sector_rotation_intelligence_engine.py` | Sector rotation contract | yes | OK | Adjusted bhavcopy + NIFTY; v5 with v4 fallback; rich evidence fields |
| `engines/research/__init__.py` | Package marker | yes | OK | — |
| `engines/research/chat_analytics_engine.py` | Conversation demand analytics | yes | OK | Missing log valid; atomic |
| `engines/research/conviction_screener_engine.py` | Efficacy-weighted conviction list | yes | OK | Hard gates before ranking; negative IC floored; neutral 50 |
| `engines/research/notes_engine.py` | Per-symbol markdown notes | yes | OK/RISK | Mutable default `tags=[]`; unlocked read-modify-write (lost updates) |
| `engines/research/score_snapshot_engine.py` | Daily score archive | yes | OK | Same-date dedupe + atomic parquet |
| `engines/research/screener_engine.py` | Universe join/filter/sort | yes | OK | 5-min in-process cache requires manual invalidation; negative limit edge |
| `engines/research/signal_efficacy_engine.py` | Point-in-time factor IC/decile | yes | OK | Honest UNMEASURED/INSUFFICIENT; atomic |
| `engines/ops/__init__.py` | Package marker | yes | OK | — |
| `engines/ops/backup_runner.py` | Stream backup.ps1 via SSE | yes | RISK | Unvalidated argv[1] forwarded as -Target to robocopy /MIR; no allowlist |
| `engines/orchestration/__init__.py` | Package marker | yes | OK | — |
| `engines/orchestration/daily_refresh.py` | 55-stage subprocess pipeline | yes | RISK | CWD-relative STATUS_FILE/STOP_FLAG; only stage 5A aborts pipeline; stop/kill handles stale PIDs; includes astro/kundli/gann stages |
| `engines/orchestration/refresh_scheduler.py` | APScheduler 18:00 IST refresh + 08:45 brief | yes | OK | UTC->IST mapping correct; singleton guard; clean |
| `engines/career/__init__.py` | Package marker | yes | OK | — |
| `engines/career/veda_p021_engine.py` | Astrology-derived career profile | yes | RISK | Hardcoded timestamp `2026-08-14`; imports fetchers (rule violation); reads v4; writes on read; validation demands 10k rows |
| `engines/career/fetchers/__init__.py` | Package marker | yes | OK | — |
| `engines/career/fetchers/career_sources_ingest.py` | Cached loaders | yes | OK/RISK | `lru_cache(maxsize=1)` stale for process lifetime; reads v4; swallows JSON errors |
| `engines/education/__init__.py` | Package marker | no | STUB | No exports |
| `engines/education/m001_existing_education_logic_inventory.py` | P023 logic inventory | no | RISK | `ROOT=parents[3]` points above repo; scans wrong tree; ~20 hardcoded paths; keyword heuristic |
| `engines/health/__init__.py` | Re-exports inventory | yes | OK | — |
| `engines/health/m001_existing_health_logic_inventory.py` | P026 logic inventory | yes | OK | Correct ROOT; bounded scan; docs artifact |
| `engines/marriage/__init__.py` | Re-exports inventory | yes | OK | — |
| `engines/marriage/m001_existing_marriage_logic_inventory.py` | P024 logic inventory | yes | RISK | Same `parents[3]` bug; default scan outside repo; test masks via tmp_path |
| `engines/progeny/__init__.py` | Re-exports inventory | yes | OK | — |
| `engines/progeny/m001_existing_progeny_logic_inventory.py` | P025 logic inventory | yes | OK | Correct ROOT; case-sensitive "D7" check |

## Per-engine findings — AI platform, chatbot, research, orchestration (62 files)

| File | Purpose | Wired? | Health | Key findings |
|---|---|---|---|---|
| `engines/ai/__init__.py` | Package marker | no | STUB | 0 bytes |
| `engines/ai/attachments/__init__.py` | Re-export attachment service | yes | OK | — |
| `engines/ai/attachments/service.py` | Upload/extract/OCR/vision + prompt context | yes | RISK | `_hydrate_stub` trusts client `excerpt` as extracted_text when storage_key missing (prompt injection into system prompt); `load()` no schema validation; vision bypasses provider chain; optional deps silently degrade |
| `engines/ai/capabilities/__init__.py` | Re-exports | yes | OK | — |
| `engines/ai/capabilities/access_policy.py` | Capability on/off/ADMIN_ONLY policy | yes | OK | Defaults all enabled; maturity strings hardcoded |
| `engines/ai/capabilities/service.py` | MIT-repo capability intake | yes | RISK | Accepts any absolute local directory path from API and scans it (no allowlist); imports private review_service helpers; approve triggers heavy inline rebuild |
| `engines/ai/chatbot/__init__.py` | Package marker | no | STUB | 0 bytes |
| `engines/ai/chatbot/chat_engine.py` | Multi-provider chat engine | yes | RISK | 1,391 lines; kundli tool result skips sanitize_reply (`verbatim=True`); 10 providers vs 4 in docstring; tautological fallback_mode; builds AgentOrchestrator + retriever every turn; sessions in-memory; broad exception swallowing |
| `engines/ai/chatbot/conversation_intelligence.py` | Deterministic conversation context | yes | OK | Recursively re-analyzes last 3 user messages; idiom lists overlap language_intelligence |
| `engines/ai/chatbot/emotional_intelligence.py` | Keyword emotion context | yes | OK | Deterministic keyword scoring |
| `engines/ai/chatbot/group_conversation.py` | Multi-speaker analysis | yes | OK | Heuristic; may over-detect names as mentions |
| `engines/ai/chatbot/intent_router.py` | Intent classification + prompts | yes | RISK | Any dated message containing "from " routes to KUNDLI; research detection triggers on any "research"; KUNDLI prompt asserts "astronomically precise"/"NEVER say you cannot"; duplicate keywords; entity regex grabs "FII" |
| `engines/ai/chatbot/language_intelligence.py` | Idiom/slang registry | yes | OK | `_ALIAS_PATTERNS` defined then overwritten (dead code); heavy import-time regex compile |
| `engines/ai/chatbot/response_adaptation.py` | Tone adaptation profile | yes | OK | `_text()` reads never-set `_source_text` (dead helper) |
| `engines/ai/chatbot/safety.py` | Output refusal/leak classification | yes | OK | 7 prompt-leak markers; pattern-based by design |
| `engines/ai/chatbot/agents/__init__.py` | Package marker | no | STUB | Empty package (abandoned agents structure) |
| `engines/ai/chatbot/tools/__init__.py` | Package marker | no | STUB | 0 bytes |
| `engines/ai/chatbot/tools/data_tools.py` | 23 LLM tools | yes | RISK | Inconsistent error contracts (dict-in-list vs []); date string compare; astro_action exposed; kundli fallback silently switches calculation paths; no caching (CSV per call) |
| `engines/ai/chatbot/tools/geocoder.py` | City -> lat/lon | yes | RISK | Hardcoded path via parents[4]; network geocoding in chat path (10s, no circuit breaker); runtime-writable cache |
| `engines/ai/chatbot/tools/kundli_calculator.py` | Personal Vedic chart calc/report | yes | RISK | Module-level KundliEngine singleton; emits astro_action BUY/HOLD/CAUTION, bullish/bearish factors; unknown birth time -> 06:00; `VEDA_TEST_SNAPSHOT_DATE` in prod; private engine internals |
| `engines/ai/chatbot/tools/kundli_interpreter.py` | BPHS interpretation tables + readings | yes | LEGACY/RISK | Marked LEGACY in inventories; ~96KB prose without per-passage provenance; module-global mutable `_EMITTED_LORDS` (not thread-safe); key mismatch `dasha` vs `current_dasha`; duplicates calculator logic |
| `engines/ai/chatbot/tools/kundli_life_guide.py` | Dasha ratings/Sade Sati summary | yes | LEGACY | Marked LEGACY; duplicates constants; hardcoded remedies/advice prose |
| `engines/ai/chatbot/tools/tool_registry.py` | 23 tool schemas + map | yes | OK | Schema descriptions contain marketing/directive claims ("single most rigorously validated signal", "PREFER over get_top_stocks") injected into prompt |
| `engines/ai/chat_history/__init__.py` | Re-exports | yes | OK | — |
| `engines/ai/chat_history/service.py` | Per-owner JSON chat history | yes | OK | No size/count cap on messages; fixed .tmp race; path-safe |
| `engines/ai/orchestration/__init__.py` | Re-exports contracts | yes | OK | — |
| `engines/ai/orchestration/case_intake.py` | Empirical case intake | yes | OK/RISK | Dual SQLite/PG path; XLSX loaded fully in memory; duplicate check per row (N scans); ORDER BY f-string from constant |
| `engines/ai/orchestration/cases.py` | CaseRecord + registry | yes | OK | INSERT OR IGNORE PG compat unverified; default case_family source-scoped |
| `engines/ai/orchestration/contracts.py` | STD-002 dataclasses/enums | yes | OK | Clean |
| `engines/ai/orchestration/orchestrator.py` | Role routing + retrieval | yes (shadow_trace only) | RISK | `run()` unused in production; eager retriever construction even though shadow_trace doesn't use it; keyword routing crude |
| `engines/ai/orchestration/patterns.py` | Pattern registry | no | ABANDONED | In-process only; never instantiated |
| `engines/ai/orchestration/persistence.py` | Durable prediction registry | yes (tests) | OK | Solid schema; `resolve_no_event` defaults DATA_VERIFIED without coverage check |
| `engines/ai/orchestration/prediction.py` | Prediction records + in-memory registry | yes | OK | Substring match for event_definition vs event_type (empty matches all) |
| `engines/ai/orchestration/reasoning.py` | CounterHypothesis/SelfCritique | tests only | ABANDONED | SelfCritique unused; minimal |
| `engines/ai/orchestration/research.py` | Research escalation + doc ingestion | yes | OK | `service_invoked=False` always; ingestion support_count=1 unconditionally |
| `engines/ai/orchestration/response_benchmark.py` | Response metrics | tests only | TEST-ONLY | timing_specificity duplicates timing_evidence; crude counts |
| `engines/ai/orchestration/validation.py` | Leakage audit + harness | tests only | TEST-ONLY | WARNING-severity leakage finding invalidates audit (severity ignored) |
| `engines/ai/orchestration/weighting.py` | WeightProfile dataclass | no | ABANDONED | Unused |
| `engines/ai/research/__init__.py` | Re-exports | yes | OK | — |
| `engines/ai/research/mcp_client.py` | Stdio JSON-RPC MCP client | yes | RISK | Spawns configured subprocesses; child inherits full env (secrets); sequential only |
| `engines/ai/research/schemas.py` | Research dataclasses | yes | OK | — |
| `engines/ai/research/service.py` | Research facade (DDGS + MCP) | yes | OK | Unbounded in-process cache; good capability gating |
| `engines/ai/research/domains/__init__.py` | Re-exports | yes | OK | — |
| `engines/ai/research/domains/vedic_astrology/__init__.py` | Re-exports | yes | OK | — |
| `engines/ai/research/domains/vedic_astrology/mission_templates.py` | 10 static templates | yes | OK | Static data |
| `engines/ai/research/domains/vedic_astrology/plugin.py` | Governed astrology research plugin | yes | RISK | Hostname-trust elevates any wisdomlib.org/archive.org URL to verified reference + clears discovery-only; hardcoded claim/conflict IDs; ~500-line payload builders; loads arbitrary JSON rules unvalidated |
| `engines/ai/research/domains/vedic_astrology/provider.py` | Corpus provider | yes | RISK | `inject_malicious_source`/`inject_unsupported_source` fixture builders reachable from mission query_strategy; upload search reads all meta JSON each run |
| `engines/ai/research/platform/__init__.py` | Lazy exports | yes | OK | — |
| `engines/ai/research/platform/contracts.py` | ~1,300-line pydantic contracts | yes | OK (oversized) | Validators; schema writes non-atomic |
| `engines/ai/research/platform/external_providers.py` | DDGS + direct HTTP retrieval | yes | RISK | SSRF via redirects (initial URL only validated); DNS names to private IPs pass; size cap after full non-streaming body read; raw snippet in passage |
| `engines/ai/research/platform/promotion.py` | Astrology promotion materializer | yes | RISK | 1,000+ lines; mutates live registry files directly (no tmp+replace/lock); concurrent promotions can race; silently skips invalid JSON; placeholder condition |
| `engines/ai/research/platform/providers.py` | Provider protocol + synthetic provider | yes | OK/RISK | SyntheticFixtureProvider registered in production service |
| `engines/ai/research/platform/runtime.py` | Background research worker | yes | OK | Lease-based; private method call; stop doesn't release in-flight lease; hostname ID collisions |
| `engines/ai/research/platform/security.py` | URI safety + sanitizer | yes | RISK | `_is_private_host` literal IPs only (no DNS); no redirect validation; narrow injection patterns; line-drop sanitizer |
| `engines/ai/research/platform/service.py` | 3,470-line platform monolith | yes | RISK | Budget clock static so max_runtime_seconds never trips; P9/P10/P12 always pass, P1 accepts BLOCKED; promotion DB+FS not atomic; prompt-injection flag never blocks; non-atomic snapshot export; synthetic fixture hard-required at init |
| `engines/ai/research/platform/store.py` | SQLite/PG persistence | yes | RISK | `next_id` RMW race; Postgres lease SELECT-then-UPSERT race; list_* full scans per dashboard call |
| `engines/ai/research/platform/synthetic.py` | Synthetic test domain plugin | yes | TEST-ONLY in prod | Registered unconditionally; missing fixture breaks service startup |
| `engines/ai/research/platform/validation.py` | Snapshot validator | yes | OK | Read-only, solid |
| `engines/ai/research/providers/__init__.py` | Re-exports | yes | OK | — |
| `engines/ai/research/providers/base.py` | Abstract provider | yes | OK | Abstract only |
| `engines/ai/research/providers/ddgs_provider.py` | DDGS search | yes | OK | Snippets returned raw; catches all errors into error |
| `engines/ai/research/providers/mcp_provider.py` | MCP research provider | yes | OK | Heuristic tool selection; process per search (latency) |

## Per-engine findings — AI knowledge (54 files)

| File | Purpose | Wired? | Health | Key findings |
|---|---|---|---|---|
| `engines/ai/knowledge/__init__.py` | Package marker | yes | STUB | 0 bytes |
| `engines/ai/knowledge/approved_core_rag.py` | Approved-core retriever/ranker | yes | RISK | `diagnostics()` recomputes lineage 5x per record; lru_cache can serve stale data; swallows corrupt JSON; imports platform service at top |
| `engines/ai/knowledge/ashtakavarga_contract_v2.py` | Hardcoded BPHS Ashtakavarga table | yes | OK | Data-only; contract hashes are literal strings, unverified |
| `engines/ai/knowledge/astrology_calculation_validation.py` | P004 validation harness | dev/scripts | RISK | 1,600 lines mostly data/markdown; global `swe.set_sid_mode`; self-referential oracle (expected regenerated from current code); hardcoded flags; non-atomic writes |
| `engines/ai/knowledge/astrology_capability_framework.py` | P013 capability registry | yes (backend) | RISK | 2,434 lines; ~1,500 lines hardcoded blueprints; arbitrary confidence floats; hardcoded data paths; non-atomic; self-referential validation |
| `engines/ai/knowledge/astrology_foundation_migration.py` | P014 foundation artifacts | tests only | RISK | `build_phase_bundle()` writes into shared artifact dirs as side effect; hardcoded summary counts; approvals self-signed "codex"; non-atomic |
| `engines/ai/knowledge/astrology_governance.py` | Registry contracts + validator | yes | OK | Clean validation; non-atomic writes; duplicate directory-map logic |
| `engines/ai/knowledge/astrology_interpretation_validation.py` | P005 validation harness | dev/scripts | RISK | Monkeypatches global `datetime.datetime`; 1,331 lines literal tables; non-atomic; hardcoded known failures/verdicts |
| `engines/ai/knowledge/astrology_ontology.py` | P003 ontology/rule models | yes | RISK | 2,471 lines; ~1,000-line literal default dataset; path inconsistency between default/custom roots; non-atomic |
| `engines/ai/knowledge/astrology_runtime_boundary.py` | P012 boundary inventory | tests only | RISK | Hardcoded "438 passed / 0 failed", unexplained_divergences=0; rebuilds bundle with live charts on each call; imports scripts; non-atomic |
| `engines/ai/knowledge/bm25_indexer.py` | Legacy BM25 pickle index | yes | LEGACY/RISK | Duplicated by unified indexer; `pickle.load`; hardwired paths; no cache (unpickles per query); no atomic/lock |
| `engines/ai/knowledge/book_ingestion_engine.py` | Manual PDF ingestion | no | LEGACY/RISK | Hardcoded `c:\Users\hp\Desktop\AstroFinance Book\...`; ASCII replace destroys Unicode; appends to production documents.jsonl; md5 ids |
| `engines/ai/knowledge/career_wealth_governance.py` | P020 career/wealth governance | tests only | OK/DUPLICATE | Static dicts; copy-paste family; counts D10 calc as production activation |
| `engines/ai/knowledge/contracts.py` | Unified evidence record | yes | OK | Solid; `**meta` splays arbitrary provenance details; duplicated constants |
| `engines/ai/knowledge/dasha_governance.py` | P016 Vimshottari timing facts | yes | OK | 365.25-day year documented; rag_diagnostics hides failures; non-atomic writes |
| `engines/ai/knowledge/document_builder.py` | Legacy RAG doc builder | yes (daily_refresh 13A) | OK/RISK | Unguarded column access crashes on schema drift; `__import__("math")` hack; snapshot date from one file only |
| `engines/ai/knowledge/education_governance.py` | P023 static registry | tests only | LEGACY/STUB | Static only; unused imports; CRLF; validate checks own constants |
| `engines/ai/knowledge/empirical_acquisition_governance.py` | Static EMP_003 record | tests only | STUB | 10-line data constant |
| `engines/ai/knowledge/faiss_indexer.py` | Legacy FAISS indexer | yes (daily_refresh 13C) | LEGACY/RISK | Instantiates SentenceTransformer on every query; duplicate of unified indexer; silently skips empty domains |
| `engines/ai/knowledge/health_governance.py` | P026 health governance bundle | tests only | OK/DUPLICATE | `_sources/_quality` copied from progeny; corrupt JSON crashes; hardcoded zero counts |
| `engines/ai/knowledge/index_updater.py` | Full RAG rebuild | no | RISK/ABANDONED | Zero callers; docstring claims scheduler; force param unused -> unified assets never refreshed daily |
| `engines/ai/knowledge/knowledge_lifecycle.py` | Document learning/compare adapter | yes | OK | Strict UTF-8 no size guard; substring claim matching rarely hits; no persistence |
| `engines/ai/knowledge/language_foundation.py` | LANG-002 localization layer | tests only | OK/RISK | Hardcoded root-relative paths; `str.format_map` on templates (KeyError risk); no caching |
| `engines/ai/knowledge/marriage_governance.py` | P024 governance bundle | tests only | RISK/DUPLICATE | Hardcoded summary values (commentaries 1, discovery_only 4, contradictions 2); non-atomic; copy-paste scaffold |
| `engines/ai/knowledge/muhurta_bala_governance.py` | Static KNOW_MUH_002 registry | tests only | STUB | Pure constant |
| `engines/ai/knowledge/muhurta_event_governance.py` | Static KNOW_MUH_003 registry | tests only | STUB | Pure constant |
| `engines/ai/knowledge/muhurta_foundation.py` | Muhurta calc primitives | yes | OK | Clean Decimal boundaries; NOAA approximation documented; rule checks fact keys only |
| `engines/ai/knowledge/muhurta_governance.py` | Static KNOW_MUH_001 registry | tests only | STUB | Pure constant |
| `engines/ai/knowledge/muhurta_recommendation_engine_rx1.py` | RX1 Muhurta recommendation | yes (backend) | RISK | Production imports three `scripts.*` modules; contract read from docs/current-state; unsupported result returns IMPLEMENTED_VALIDATED/ENABLED; missing contract raises |
| `engines/ai/knowledge/muhurta_transition_source.py` | Transition discovery | yes | OK | Private KundliEngine internals; bisection with caps; module-level engine cache unlocked |
| `engines/ai/knowledge/muhurta_window_search.py` | Bounded window search | yes | OK/RISK | Imports RX1 private helpers; per-window errors -> synthetic abstentions (silent degradation); heavy ephemeris use |
| `engines/ai/knowledge/progeny_governance.py` | P025 governance bundle | tests only | OK/DUPLICATE | Copy of health governance; hidden `__import__` dependency; corrupt JSON crashes; hardcoded counts |
| `engines/ai/knowledge/property_governance.py` | P029 static registry | no | STUB/ABANDONED | 20-line dead file, stale keys |
| `engines/ai/knowledge/prospective_pilot_governance.py` | Static PRED_004 record | tests only | STUB | 12-line data constant |
| `engines/ai/knowledge/research_tier_corpus.py` | Research-tier corpus builder | lazy import | OK | Hardcoded relative paths; substring phase matching; whole docs as one giant doc; swallows decode errors |
| `engines/ai/knowledge/response_quality.py` | Response metrics/dedupe | yes | OK | Clean; substring safety detection; arbitrary 80-char threshold |
| `engines/ai/knowledge/retrieval_benchmark.py` | Retrieval benchmark | tests only | RISK | `_source_matches_case` ORs criteria -> inflated hit rate; relative import; heavy setup |
| `engines/ai/knowledge/retrieval_rollout.py` | Legacy bundle assembly/shadow log | yes | DUPLICATE | Large helpers duplicated in unified_retriever; unbounded shadow audit JSONL |
| `engines/ai/knowledge/retriever.py` | Legacy hybrid BM25+FAISS RRF | yes | LEGACY/DUPLICATE | Duplicates unified logic; no trust-zone filtering; silent [] on errors |
| `engines/ai/knowledge/review_service.py` | Knowledge review workflow | yes | RISK | 1,110 lines; no locking on approved JSONL/records (lost updates); merge target unverified; substring search; no schema versioning; synchronous full retrieval rebuild on approval |
| `engines/ai/knowledge/shadbala_engine.py` | P018-R2 Shadbala | yes | RISK | Wrong UCCHA offsets (Jupiter/Saturn/Venus), no-op Vimshopaka weights, swapped legacy values, hardcoded Kala Bala 15.0, unused args, Saptavargaja missing |
| `engines/ai/knowledge/source_witness_governance.py` | Source->witness governance models | yes (scripts/tests) | OK | Well-structured; dead ID_RE; duplicate IDs keep last silently |
| `engines/ai/knowledge/spirituality_governance.py` | P031 static registry | tests only | STUB | Static constant |
| `engines/ai/knowledge/strength_governance.py` | P018 strength governance | tests only | RISK | `validate_r2_bundle` always returns is_valid True; VERIFIED claims hardcoded; docs claim no unexplained constants; stale BLOCKED vs implemented |
| `engines/ai/knowledge/travel_relocation_governance.py` | P030 static registry | tests only | STUB | Static constant |
| `engines/ai/knowledge/unified_bm25_indexer.py` | Unified BM25 index | yes | OK/RISK | `pickle.load`; query ignores instance path; unpickles per query; duplicate tokenizer |
| `engines/ai/knowledge/unified_corpus_builder.py` | Unified corpus builder | yes | OK | Atomic write-if-changed; input hash changes with derived fields; skips invalid lines with warning |
| `engines/ai/knowledge/unified_faiss_indexer.py` | Unified FAISS indexer | yes | OK/RISK | Loads SentenceTransformer per query; module constants not injectable; duplicate of legacy |
| `engines/ai/knowledge/unified_retriever.py` | Primary hybrid retriever | yes | RISK/DUPLICATE | ~250 lines duplicated from retrieval_rollout; repeated decoration; query words "research/candidate/archive" auto-unlock research zones; silent [] on failures |
| `engines/ai/knowledge/unified_runtime_sync.py` | Rebuild unified assets after approval | yes | RISK | Synchronous full corpus+BM25+embedding rebuild in request path; returns ok when FAISS failed; broad swallow |
| `engines/ai/knowledge/varga_governance.py` | P015 Varga registry | yes | OK/RISK | Uses `KundliEngine.__new__` to call private method; unknown method fallback silently; 3 copies of varga_sign; non-atomic |
| `engines/ai/knowledge/wealth_governance.py` | P022 static registry | tests only | LEGACY/STUB | UTF-8 BOM; CRLF; unused KundliEngine import; static only |
| `engines/ai/knowledge/yoga_dosha_governance.py` | P017 rule evaluator | yes | RISK | Unknown rule KeyError; unknown operators silently fall back to equality; fixture classification by substring; fake legacy comparison; non-atomic |
| `engines/ai/knowledge/yoga_dosha_research_p017_r1.py` | P017-R1 claim bindings | tests only | RISK | Shadow fixtures call wrong rule for Manglik/cancellation/school-variance and hardcode classifications (fake validation); non-atomic export |

## Cross-cutting themes

1. **Safety vs. wiring:** live trading is reachable (but currently broken) without a backtest gate; risk checks pass by default; broker read-only guards are mostly sound but have edge gaps.
2. **Data provenance:** fabricated/estimated dates, blended yfinance values, zero-filled missing values, label drift between producers and consumers (ML, trade conviction).
3. **Raw-data immutability:** violated in equity acquisition (ISIN backfill, corrupt-file delete, force refresh), classification refresh (raw index constituents), and report files written into raw directories.
4. **Validation theatre:** several astrology/foundation/R2 "validators" are hardcoded or regenerate expected values from the code under test; synthetic fixtures are registered in production research service.
5. **Duplication and drift:** classification v1/v2/v4/v5, security master v1/v2, index intelligence v1/v2/backup, legacy vs unified RAG, two ORB backtesters, duplicated participant constants, kundli calculator/interpreter/life-guide tables.
6. **Orphans and legacy:** ~30 engines are unwired (theme pipeline, index engines, legacy classifiers, v1/v2 masters, `cache_manager.py` 0 bytes, `index_intelligence_engine_v1_backup.py`).
7. **Import-time side effects:** config mkdirs + pandas monkey-patch; singleton KundliEngine; import-time mkdir in company_name_mapping; network holiday refresh at import in acquisition main path.
8. **Performance/reliability:** embedding model loaded per query; synchronous full RAG rebuilds in request paths; unbounded logs and caches; non-atomic writes across legacy engines; missing directory creation crashes in two index engines.
9. **No hardcoded secrets** were found in `engines/`; keys come from env/keyring/Fernet. Credential-handling concerns are structural (key stored beside ciphertext, secrets in URL params, broad secrets stored for "read-only" brokers).
