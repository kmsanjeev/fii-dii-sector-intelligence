# Worktree dirty-file classification audit

Generated: 2026-12-29 (local repo state)

Total entries: **2944** (modified tracked: 2170, untracked: 774)

Full per-file mapping: `WORKTREE_DIRTY_CLASSIFICATION_2026-12-29.csv`.

## Summary by suggested commit order

| Order | Bucket | Label | Entries | Modified | Untracked | Notes |
|---:|---|---|---:|---:|---:|---|
| 1 | `01_astro_kundli_code` | Astrology / Kundli engine code | 2 | 2 | 0 | Kundli bulk CLI entry point + stock kundli cache freshness; coordinate with daily_refresh KU stage and astro data. |
| 2 | `02_astro_kundli_data` | Kundli 2026-12-28 astro cache data | 2473 | 1960 | 513 | 2,471 changed kundli JSONs (1,958 updated existing + 513 new) + kundli_signals.csv + market_astro_context.json. Generated FII-DII astro output. |
| 3 | `05_rsi_cross` | RSI Cross workspace | 9 | 9 | 0 | RSI Cross engines/router/frontend shared page/docs; tests/rsi_cross remain tracked in PR. |
| 4 | `06_broker_portfolio` | Broker MCP / Open API + Portfolio | 25 | 12 | 13 | Broker adapters, sync/book snapshots, broker logos, Broker/Portfolio pages/tests, broker docs. |
| 5 | `07_trade_desk_futures_playbook` | Trade Desk / Futures Playbook | 19 | 1 | 18 | Read-only playbook, Paper Book, confirmation, replay, intraday store/backtest, NSE quotes, UI/tests/scripts. |
| 6 | `22_live_indices_marquee` | Live indices marquee | 4 | 1 | 3 | 1s NSE allIndices backend + IndicesTicker UI + tests. |
| 7 | `08_data_control_pipeline` | Data Control / acquisition / pipeline | 20 | 18 | 2 | Acquisition engines, daily_refresh, data_ops, data_loader, charts, DataControl UI/tests, data docs. NOTE: daily_refresh.py contains mixed stage changes. |
| 8 | `09_market_intelligence_classification` | Market intelligence / classification / sector flow | 11 | 10 | 1 | Classification refresh, participant engines, sector flow/rotation, market/stocks routers, tests + docs. |
| 9 | `10_fundamentals_corporate_intelligence` | Fundamentals / corporate / management intelligence | 29 | 22 | 7 | Fundamentals engines, corporate/management engines, market intelligence engines, stock fundamental evidence, tests/docs. |
| 10 | `23_risk_quant_ml` | Risk / quant / ML analytics | 14 | 5 | 9 | Risk engines/router, analytics (RRG/MaxPain), ML scorer, quantitative tests/docs. |
| 11 | `21_veda_ai_research_admin` | VEDA / AI research / Admin UI | 9 | 8 | 1 | AI orchestration + research store, admin empirical intake/console tiles, Admin page/test. |
| 12 | `15_auth_security` | Auth / security / platform entrypoint | 7 | 6 | 1 | Auth store, AuthGate/Login UI, backend main startup, auth docs. NOTE: main.py also registers feature routers. |
| 13 | `16_frontend_platform_ui` | Frontend platform UI / shell / tests | 24 | 12 | 12 | App shell, CSS, platform charts/banner, Dashboard/Report/Sectors pages, assets/fonts/icons/utils, generic tests. |
| 14 | `24_frontend_api_client_shared` | Frontend shared API client | 1 | 1 | 0 | frontend/src/api/client.ts ONLY — shared contract file touched by multiple features; decide whether to split by hunk or land as a foundational commit before UI features. |
| 15 | `19_postgres_migration` | PostgreSQL migration / DB layer | 15 | 0 | 15 | Alembic config/migrations, backend/db, PG datasets/history, migration scripts. |
| 16 | `20_config_and_dependencies` | Config / dependencies | 3 | 3 | 0 | .env.example, engines/common/config.py, requirements.txt. NOTE: config.py shared by multiple features. |
| 17 | `18_docs_governance` | Docs / governance / project guidance | 8 | 8 | 0 | Root README/CLAUDE docs, master roadmap/architecture, phase list, engine CLAUDE docs. |
| 18 | `17_audits_design_evidence_docs` | Audit / design / current-state evidence artifacts | 106 | 0 | 106 | docs/audits, docs/design, docs/current-state snapshots; generated evidence/report files. |
| 19 | `11_nse_delivery_backfill_data` | NSE delivery backfill data | 56 | 0 | 56 | 55 delivery CSVs under data/NSE/delivery/2026 + delivery_backfill_status.json (generated acquisition data). |
| 20 | `12_market_raw_and_derived_data` | NSE / historical / reference / reports data | 32 | 24 | 8 | NSE master/corporate actions/fpi/indices/results/shareholding, historical institutional, reference, reports, portfolio data snapshots. |
| 21 | `13_rag_knowledge_indexes_data` | RAG knowledge indexes data | 18 | 18 | 0 | FAISS/BM25/JSONL/CSV files under data/intelligence/rag_knowledge (generated indexes). |
| 22 | `14_intelligence_outputs_data` | Intelligence outputs data | 59 | 50 | 9 | Generated intelligence CSV/JSON snapshots (scores, flows, signals, concall, risk/MC outputs, pipeline_status). |

## Shared / mixed files to review before committing

- `backend/main.py` — bucket `15_auth_security` (M, +19/-0)
- `engines/common/config.py` — bucket `20_config_and_dependencies` (M, +19/-0)
- `engines/orchestration/daily_refresh.py` — bucket `08_data_control_pipeline` (M, +170/-16)
- `frontend/src/api/client.ts` — bucket `24_frontend_api_client_shared` (M, +384/-3)
- `frontend/src/App.tsx` — bucket `16_frontend_platform_ui` (M, +2/-0)
- `frontend/src/components/ui/AppShell.tsx` — bucket `16_frontend_platform_ui` (M, +25/-1)
- `docs/governance/MASTER_ROADMAP.md` — bucket `18_docs_governance` (M, +119/-1)
- `engines/intelligence/technical_engine.py` — bucket `10_fundamentals_corporate_intelligence` (M, +21/-1)
- `backend/routers/market.py` — bucket `09_market_intelligence_classification` (M, +27/-14)
- `backend/routers/stocks.py` — bucket `09_market_intelligence_classification` (M, +134/-34)
- `backend/services/data_loader.py` — bucket `08_data_control_pipeline` (M, +43/-6)
- `backend/routers/charts.py` — bucket `08_data_control_pipeline` (M, +2/-2)

## Full path groups (non-huge buckets)

### 1 — `01_astro_kundli_code` (2 entries)

- `[M]` `backend/routers/kundli.py` — +18/-3
- `[M]` `engines/intelligence/kundli_engine.py` — +17/-11

### 2 — `02_astro_kundli_data` (2473 entries — see CSV for every path)

- `data/intelligence/kundli/…` — 2471
- `data/intelligence/kundli_signals.csv/…` — 1
- `data/intelligence/market_astro_context.json/…` — 1

### 3 — `05_rsi_cross` (9 entries)

- `[M]` `backend/routers/rsi_cross.py` — +1/-2
- `[M]` `docs/decisions/ADR-025-RSI-Cross-Native-Integration.md` — +9/-1
- `[M]` `docs/modules/RSI_CROSS.md` — +4/-2
- `[M]` `engines/rsi_cross/builder.py` — +9/-6
- `[M]` `engines/rsi_cross/nse_mcp.py` — +113/-1
- `[M]` `engines/rsi_cross/saved_screens.py` — +62/-19
- `[M]` `engines/rsi_cross/service.py` — +26/-10
- `[M]` `engines/rsi_cross/store.py` — +148/-2
- `[M]` `frontend/src/pages/rsi-cross/shared.tsx` — +4/-18

### 4 — `06_broker_portfolio` (25 entries)

- `[M]` `backend/routers/broker.py` — +69/-2
- `[M]` `backend/routers/portfolio.py` — +28/-4
- `[M]` `docs/architecture/BROKER_ARCHITECTURE.md` — +40/-0
- `[M]` `docs/modules/BROKER_INTEGRATIONS_TOP12.md` — +29/-5
- `[M]` `engines/broker/mcp_broker.py` — +818/-152
- `[M]` `engines/broker/mcp_intraday.py` — +47/-28
- `[M]` `engines/broker/sync_engine.py` — +124/-23
- `[M]` `engines/portfolio/portfolio_engine.py` — +133/-22
- `[??]` `frontend/public/broker-logos/angel-one.png` — 607B
- `[??]` `frontend/public/broker-logos/dhan.png` — 1,014B
- `[??]` `frontend/public/broker-logos/groww.png` — 1,317B
- `[??]` `frontend/public/broker-logos/hdfc-sky.png` — 291B
- `[??]` `frontend/public/broker-logos/icici-securities.png` — 2,276B
- `[??]` `frontend/public/broker-logos/indmoney.png` — 2,032B
- `[??]` `frontend/public/broker-logos/kotak-neo.png` — 958B
- `[??]` `frontend/public/broker-logos/motilal-oswal.png` — 815B
- `[??]` `frontend/public/broker-logos/paytm-money.png` — 1,289B
- `[??]` `frontend/public/broker-logos/sbicap.jpg` — 1,164B
- `[??]` `frontend/public/broker-logos/upstox.png` — 667B
- `[??]` `frontend/public/broker-logos/zerodha-kite.png` — 544B
- `[M]` `frontend/src/pages/BrokerPage.tsx` — +5/-4
- `[M]` `frontend/src/pages/PortfolioPage.tsx` — +464/-70
- `[M]` `frontend/src/test/PortfolioPage.test.tsx` — +88/-10
- `[M]` `tests/test_broker_holdings_portfolio.py` — +41/-2
- `[??]` `tests/test_dhan_multi_account.py` — 17,382B

### 5 — `07_trade_desk_futures_playbook` (19 entries)

- `[??]` `backend/routers/futures_playbook.py` — 8,695B
- `[??]` `backend/services/futures_playbook.py` — 28,784B
- `[??]` `backend/services/intraday_ingest.py` — 4,799B
- `[??]` `backend/services/nse_stock_quotes.py` — 9,545B
- `[??]` `backend/services/paper_costs.py` — 3,991B
- `[??]` `backend/services/playbook_confirmation.py` — 8,796B
- `[??]` `backend/services/playbook_paper_book.py` — 34,152B
- `[??]` `backend/services/playbook_replay.py` — 16,164B
- `[M]` `docs/modules/EXECUTION_PLATFORM.md` — +50/-0
- `[??]` `engines/backtest/intraday_futures_backtest.py` — 18,414B
- `[??]` `engines/backtest/intraday_store.py` — 13,390B
- `[??]` `frontend/src/pages/FuturesPlaybookPage.tsx` — 48,386B
- `[??]` `frontend/src/test/FuturesPlaybookPage.test.tsx` — 20,693B
- `[??]` `scripts/backfill_intraday_5m.py` — 6,090B
- `[??]` `tests/test_futures_playbook.py` — 7,549B
- `[??]` `tests/test_futures_playbook_paper.py` — 21,701B
- `[??]` `tests/test_intraday_futures_backtest.py` — 5,532B
- `[??]` `tests/test_playbook_confirmation.py` — 4,096B
- `[??]` `tests/test_playbook_replay.py` — 11,172B

### 6 — `22_live_indices_marquee` (4 entries)

- `[??]` `backend/services/live_indices.py` — 24,414B
- `[M]` `frontend/src/components/platform/IndicesTicker.tsx` — +91/-20
- `[??]` `frontend/src/test/IndicesTicker.test.tsx` — 4,469B
- `[??]` `tests/test_live_indices_marquee.py` — 13,474B

### 7 — `08_data_control_pipeline` (20 entries)

- `[M]` `backend/routers/charts.py` — +2/-2
- `[M]` `backend/routers/data_ops.py` — +718/-201
- `[M]` `backend/services/data_loader.py` — +43/-6
- `[M]` `docs/architecture/DATA_ARCHITECTURE.md` — +51/-0
- `[M]` `docs/modules/DATA_CONTROL_BACKFILL_PROGRESS.md` — +68/-0
- `[M]` `engines/acquisition/nse_equity_acquisition_engine.py` — +112/-37
- `[M]` `engines/acquisition/nse_fno_acquisition_engine.py` — +221/-25
- `[M]` `engines/acquisition/stock_history_builder.py` — +12/-3
- `[M]` `engines/common/holiday_engine.py` — +12/-2
- `[M]` `engines/common/run_progress.py` — +3/-0
- `[M]` `engines/orchestration/daily_refresh.py` — +170/-16
- `[M]` `frontend/src/pages/ChartsPage.tsx` — +2/-0
- `[M]` `frontend/src/pages/DataControlPage.css` — +9/-0
- `[M]` `frontend/src/pages/DataControlPage.tsx` — +322/-27
- `[M]` `frontend/src/test/DataControlPage.test.tsx` — +100/-2
- `[M]` `tests/test_data_ops_progress.py` — +11/-0
- `[??]` `tests/test_data_ops_run_history.py` — 3,973B
- `[M]` `tests/test_nse_equity_acquisition_schema.py` — +29/-0
- `[??]` `tests/test_pipeline_stop.py` — 2,109B
- `[M]` `tests/test_stock_history_builder_sanity.py` — +34/-0

### 8 — `09_market_intelligence_classification` (11 entries)

- `[M]` `backend/routers/market.py` — +27/-14
- `[M]` `backend/routers/stocks.py` — +134/-34
- `[M]` `docs/modules/MARKET_HEATMAP.md` — +1/-1
- `[M]` `docs/modules/SECTOR_INTELLIGENCE.md` — +19/-0
- `[M]` `engines/analytics/classification_refresh_engine.py` — +98/-1
- `[M]` `engines/participant/participant_acquisition_engine.py` — +12/-2
- `[M]` `engines/participant/sector_capital_flow_engine.py` — +46/-12
- `[M]` `engines/participant/sector_rotation_intelligence_engine.py` — +54/-18
- `[M]` `tests/test_classification_refresh.py` — +32/-0
- `[??]` `tests/test_sector_capital_flow_etf.py` — 1,395B
- `[M]` `tests/test_sector_rotation_contract.py` — +26/-0

### 9 — `10_fundamentals_corporate_intelligence` (29 entries)

- `[M]` `backend/services/fundamental_evidence.py` — +49/-2
- `[M]` `docs/modules/STOCK_INTELLIGENCE.md` — +21/-1
- `[M]` `engines/corporate/announcement_intelligence_engine.py` — +6/-4
- `[M]` `engines/corporate/corporate_action_intelligence_engine.py` — +19/-6
- `[??]` `engines/fundamentals/altman_zscore_em_engine.py` — 1,594B
- `[??]` `engines/fundamentals/ca_adjust.py` — 6,118B
- `[M]` `engines/fundamentals/extended_financials_engine.py` — +415/-182
- `[M]` `engines/fundamentals/financial_results_engine.py` — +582/-51
- `[??]` `engines/fundamentals/integrated_filings.py` — 34,163B
- `[??]` `engines/fundamentals/piotroski_fscore_engine.py` — 3,156B
- `[M]` `engines/fundamentals/shareholding_engine.py` — +760/-325
- `[M]` `engines/fundamentals/valuation_engine.py` — +698/-184
- `[M]` `engines/intelligence/agm_intelligence_engine.py` — +165/-235
- `[M]` `engines/intelligence/concall_signal_engine.py` — +10/-2
- `[M]` `engines/intelligence/consensus_engine.py` — +24/-16
- `[M]` `engines/intelligence/gann_engine.py` — +34/-28
- `[M]` `engines/intelligence/insider_trade_engine.py` — +220/-59
- `[M]` `engines/intelligence/key_levels_engine.py` — +92/-24
- `[M]` `engines/intelligence/news_sentiment_engine.py` — +10/-4
- `[M]` `engines/intelligence/price_momentum_engine.py` — +126/-100
- `[M]` `engines/intelligence/technical_engine.py` — +21/-1
- `[M]` `engines/intelligence/watchlist_metrics_engine.py` — +19/-2
- `[M]` `engines/management/holding_trend_engine.py` — +123/-94
- `[M]` `engines/management/management_sentiment_engine.py` — +5/-2
- `[M]` `tests/test_financial_results_acquisition.py` — +7/-1
- `[M]` `tests/test_fundamental_evidence.py` — +25/-0
- `[??]` `tests/test_insider_trade_cache.py` — 1,911B
- `[??]` `tests/test_integrated_filings_cache.py` — 1,531B
- `[??]` `tests/test_shareholding_incremental.py` — 2,351B

### 10 — `23_risk_quant_ml` (14 entries)

- `[M]` `backend/routers/risk.py` — +19/-0
- `[??]` `engines/analytics/enhanced_rrg_engine.py` — 2,699B
- `[??]` `engines/analytics/max_pain_gex_engine.py` — 2,561B
- `[M]` `engines/ml/ml_scorer.py` — +4/-0
- `[M]` `engines/risk/factor_model_engine.py` — +29/-17
- `[??]` `engines/risk/multi_factor_risk_adapter.py` — 2,941B
- `[??]` `engines/risk/multi_factor_risk_engine.py` — 13,552B
- `[M]` `engines/risk/portfolio_risk_engine.py` — +17/-2
- `[??]` `engines/risk/risk_engine_mode.py` — 779B
- `[??]` `engines/risk/risk_reconciliation.py` — 2,413B
- `[M]` `engines/risk/stress_test_engine.py` — +49/-36
- `[??]` `tests/test_multi_factor_risk_engine.py` — 6,924B
- `[??]` `tests/test_quantitative_phase3_phase4.py` — 3,141B
- `[??]` `tests/test_risk_engine_mode_gate.py` — 1,258B

### 11 — `21_veda_ai_research_admin` (9 entries)

- `[M]` `engines/ai/orchestration/case_intake.py` — +54/-8
- `[M]` `engines/ai/orchestration/cases.py` — +61/-8
- `[M]` `engines/ai/orchestration/persistence.py` — +61/-8
- `[M]` `engines/ai/research/platform/store.py` — +40/-7
- `[M]` `frontend/src/components/admin/CareerOverviewTile.tsx` — +71/-44
- `[M]` `frontend/src/components/admin/EmpiricalCaseIntake.tsx` — +445/-31
- `[M]` `frontend/src/components/admin/ResearchAdminConsole.tsx` — +239/-165
- `[M]` `frontend/src/pages/AdminPage.tsx` — +610/-227
- `[??]` `frontend/src/test/AdminPage.test.tsx` — 3,746B

### 12 — `15_auth_security` (7 entries)

- `[M]` `backend/auth/store.py` — +56/-13
- `[M]` `backend/main.py` — +19/-0
- `[M]` `docs/modules/AUTH_HARDENING.md` — +31/-6
- `[M]` `docs/modules/PRODUCTION_AUTH_ENABLEMENT.md` — +5/-0
- `[M]` `frontend/src/components/auth/AuthGate.tsx` — +3/-2
- `[??]` `frontend/src/pages/LoginPage.css` — 6,371B
- `[M]` `frontend/src/pages/LoginPage.tsx` — +137/-62

### 13 — `16_frontend_platform_ui` (24 entries)

- `[M]` `docs/architecture/GUI_ARCHITECTURE.md` — +12/-0
- `[M]` `docs/modules/GUI_PLATFORM.md` — +93/-5
- `[??]` `frontend/public/fonts/IBMPlexMono-400.woff2` — 14,648B
- `[??]` `frontend/public/fonts/IBMPlexMono-500.woff2` — 14,904B
- `[??]` `frontend/public/fonts/IBMPlexMono-600.woff2` — 15,588B
- `[??]` `frontend/public/fonts/InstrumentSans-400700.woff2` — 30,092B
- `[??]` `frontend/public/icons/user-3d-motion.svg` — 5,524B
- `[M]` `frontend/src/App.tsx` — +2/-0
- `[M]` `frontend/src/components/platform/RegimeBanner.tsx` — +50/-8
- `[M]` `frontend/src/components/platform/SharedPriceChart.tsx` — +6/-2
- `[M]` `frontend/src/components/platform/StockChart.tsx` — +2/-1
- `[M]` `frontend/src/components/ui/AppShell.tsx` — +25/-1
- `[M]` `frontend/src/index.css` — +44/-0
- `[M]` `frontend/src/pages/Dashboard.tsx` — +4/-4
- `[??]` `frontend/src/pages/ReportPage.css` — 30,109B
- `[M]` `frontend/src/pages/ReportPage.tsx` — +1166/-900
- `[M]` `frontend/src/pages/SectorsPage.tsx` — +37/-24
- `[M]` `frontend/src/test/AppRouteBaseline.test.tsx` — +8/-0
- `[??]` `frontend/src/utils/marketHours.ts` — 1,442B
- `[??]` `scripts/audit_data/stock_page_audit_universe_150.csv` — 24,236B
- `[??]` `scripts/audit_stock_page.py` — 138,739B
- `[??]` `tests/test_audit_stock_page_harness.py` — 6,098B
- `[??]` `tests/test_phase0_known_bugs.py` — 12,457B
- `[??]` `tests/test_phase1_fixes.py` — 3,884B

### 14 — `24_frontend_api_client_shared` (1 entries)

- `[M]` `frontend/src/api/client.ts` — +384/-3

### 15 — `19_postgres_migration` (15 entries)

- `[??]` `alembic.ini` — 627B
- `[??]` `backend/db/__init__.py` — 202B
- `[??]` `backend/db/compat.py` — 2,670B
- `[??]` `backend/db/engine.py` — 1,882B
- `[??]` `backend/db/schema.py` — 18,317B
- `[??]` `engines/common/pg_datasets.py` — 24,381B
- `[??]` `engines/common/pg_stock_history.py` — 16,160B
- `[??]` `migrations/env.py` — 1,559B
- `[??]` `migrations/script.py.mako` — 504B
- `[??]` `migrations/versions/20261227_0001_initial_existing_dbs.py` — 700B
- `[??]` `migrations/versions/20261227_0002_pred_persistence.py` — 902B
- `[??]` `migrations/versions/20261227_0003_dataset_catalog.py` — 594B
- `[??]` `migrations/versions/20261227_0004_stock_history.py` — 965B
- `[??]` `scripts/migrate_csv_parquet_to_postgres.py` — 8,626B
- `[??]` `scripts/migrate_existing_dbs_to_postgres.py` — 9,570B

### 16 — `20_config_and_dependencies` (3 entries)

- `[M]` `.env.example` — +5/-0
- `[M]` `engines/common/config.py` — +19/-0
- `[M]` `requirements.txt` — +2/-0

### 17 — `18_docs_governance` (8 entries)

- `[M]` `CLAUDE.md` — +10/-1
- `[M]` `README.md` — +9/-0
- `[M]` `docs/CLAUDE.md` — +1/-1
- `[M]` `docs/architecture/MASTER_ARCHITECTURE.md` — +19/-0
- `[M]` `docs/governance/MASTER_ROADMAP.md` — +119/-1
- `[M]` `docs/phase_list.csv` — +45/-34
- `[M]` `engines/CLAUDE.md` — +16/-1
- `[M]` `engines/fundamentals/CLAUDE.md` — +12/-0

### 18 — `17_audits_design_evidence_docs` (106 entries — see CSV for every path)

- `docs/audits/post_pipeline_stock_reaudit_2026-12-27/…` — 15
- `docs/current-state/quantitative-phase2-multi-factor-risk-stress-engine-001/…` — 6
- `docs/current-state/quantitative-phase3-phase4-vectorized-modules-001/…` — 6
- `docs/design/report_redesign_draft_pages/…` — 4
- `docs/design/report_redesign_draft_v2_pages/…` — 4
- `docs/audits/360ONE_REAUDIT_2026-12-27.md/…` — 1
- `docs/audits/360ONE_REAUDIT_FINDINGS_2026-12-27.csv/…` — 1
- `docs/audits/360ONE_REAUDIT_POST_PIPELINE_CHECKS_2026-12-27.csv/…` — 1
- `docs/audits/360ONE_REAUDIT_POST_PIPELINE_RAW_2026-12-27.csv/…` — 1
- `docs/audits/360ONE_REAUDIT_POST_PIPELINE_SUMMARY_2026-12-27.csv/…` — 1
- `docs/audits/360ONE_REAUDIT_PRE_PIPELINE_CHECKS_2026-12-27.csv/…` — 1
- `docs/audits/360ONE_REAUDIT_PRE_PIPELINE_RAW_2026-12-27.csv/…` — 1
- `docs/audits/360ONE_REAUDIT_PRE_PIPELINE_SUMMARY_2026-12-27.csv/…` — 1
- `docs/audits/BHARATFORG_REAUDIT_2026-12-27.md/…` — 1
- `docs/audits/FINAL_AUDIT_VERDICT_150_STOCKS_2026-12-27.md/…` — 1
- `docs/audits/FINAL_VERDICT_150_STOCKS_2026-12-27.csv/…` — 1
- `docs/audits/FIX_PLAN_AND_RECHECK_2026-12-27.md/…` — 1
- `docs/audits/FIX_PLAN_TASKS_2026-12-27.csv/…` — 1
- `docs/audits/NIFTY50_STOCK_PAGE_AUDIT_2026-12-26.md/…` — 1
- `docs/audits/NSE_MCP_MIGRATION_ASSESSMENT_2026-12-27.md/…` — 1
- `docs/audits/NYKAA_REAUDIT_2026-12-27.md/…` — 1
- `docs/audits/OTHER_BUCKET_816_20261224.csv/…` — 1
- `docs/audits/OTHER_BUCKET_816_SCREENER_VALIDATION_2026-12-28.csv/…` — 1
- `docs/audits/OTHER_BUCKET_816_SCREENER_VALIDATION_2026-12-28.md/…` — 1
- `docs/audits/PAGEIND_REAUDIT_2026-12-27.md/…` — 1
- `docs/audits/PAGEIND_REAUDIT_AFTER_DAILY_CHECKS_2026-12-27.csv/…` — 1
- `docs/audits/PAGEIND_REAUDIT_AFTER_DAILY_SUMMARY_2026-12-27.csv/…` — 1
- `docs/audits/PAGEIND_REAUDIT_AFTER_FIXES_CHECKS_2026-12-27.csv/…` — 1
- `docs/audits/PAGEIND_REAUDIT_AFTER_FIXES_RAW_2026-12-27.csv/…` — 1
- `docs/audits/PAGEIND_REAUDIT_AFTER_FIXES_SUMMARY_2026-12-27.csv/…` — 1

### 19 — `11_nse_delivery_backfill_data` (56 entries — see CSV for every path)

- `data/NSE/delivery/2026/…` — 55
- `data/NSE/delivery/delivery_backfill_status.json/…` — 1

### 20 — `12_market_raw_and_derived_data` (32 entries — see CSV for every path)

- `data/NSE/equity_master/…` — 9
- `data/NSE/results/…` — 5
- `data/NSE/corporate_actions/…` — 3
- `data/NSE/fpi/…` — 3
- `data/NSE/shareholding/…` — 3
- `data/historical/institutional/…` — 2
- `data/NSE/indices/…` — 1
- `data/reference/company_classification_screener_verified.csv/…` — 1
- `data/reference/company_classification_v5.csv/…` — 1
- `data/reference/company_classification_v5_meta.json/…` — 1
- `data/reference/etf_instruments.csv/…` — 1
- `data/reports/DMB_2026-08-20.md/…` — 1
- `data/reports/DMB_2026-12-25.md/…` — 1

### 21 — `13_rag_knowledge_indexes_data` (18 entries — see CSV for every path)

- `data/intelligence/rag_knowledge/…` — 18

### 22 — `14_intelligence_outputs_data` (59 entries — see CSV for every path)

- `data/intelligence/ml_features/…` — 2
- `data/intelligence/agm_signals.csv/…` — 1
- `data/intelligence/alert_state.json/…` — 1
- `data/intelligence/announcement_signals.csv/…` — 1
- `data/intelligence/astro_signals.csv/…` — 1
- `data/intelligence/block_bulk_deals.csv/…` — 1
- `data/intelligence/bull_run_probability.csv/…` — 1
- `data/intelligence/bull_run_watchlist.csv/…` — 1
- `data/intelligence/chat_analytics.csv/…` — 1
- `data/intelligence/company_announcements.csv/…` — 1
- `data/intelligence/concall_seen_ids.json/…` — 1
- `data/intelligence/concall_signals.csv/…` — 1
- `data/intelligence/concall_summary.csv/…` — 1
- `data/intelligence/consensus_scores.csv/…` — 1
- `data/intelligence/conviction_screener.csv/…` — 1
- `data/intelligence/corporate_action_signals.csv/…` — 1
- `data/intelligence/corporate_confidence_scores.csv/…` — 1
- `data/intelligence/deal_records.csv/…` — 1
- `data/intelligence/event_calendar.csv/…` — 1
- `data/intelligence/factor_model_summary.csv/…` — 1
- `data/intelligence/factor_returns.csv/…` — 1
- `data/intelligence/fno_intelligence.csv/…` — 1
- `data/intelligence/gann_signals.csv/…` — 1
- `data/intelligence/global_snapshot.csv/…` — 1
- `data/intelligence/history/…` — 1
- `data/intelligence/index_options.csv/…` — 1
- `data/intelligence/institutional_deal_signals.csv/…` — 1
- `data/intelligence/key_levels.csv/…` — 1
- `data/intelligence/market_breadth.csv/…` — 1
- `data/intelligence/market_context.json/…` — 1
