# Phase 0 — Pre-Fix Baseline Manifest (2026-12-27)

Frozen before any engine fixes (Phase 1 has not started). This snapshot is the rollback anchor for the full 150-stock fix programme and stays until Phase 4 sign-off (G1–G11 pass + 2 consecutive clean daily runs).

## Snapshot identity

| Field | Value |
|---|---|
| Freeze created (UTC) | 2026-12-26T19:07:36+00:00 |
| Git branch / commit at freeze | `feat/broker-mcp-connections` / `8dd418377c9c38e3b29efbff302de8808bb8d274` |
| Audit baseline date | 2026-12-27 (data anchored to NSE EOD 2026-12-24) |
| Backup directory (external, not in repo) | `D:\Projects\fii-dii-backups\phase0_2026-12-27` |
| Files backed up | 42 files, 32,420,429 bytes (32.4 MB) |
| Manifest copy in repo | `docs/audits/PHASE0_BASELINE_MANIFEST_2026-12-27.json` |
| SHA256 of manifest copy | `99b07f5d6c90d8510cdac0b9b43f6b5c70c96801590b84b436d0334f70cc1954` |
| Universe config copy | `scripts/audit_data/stock_page_audit_universe_150.csv` (identical to `docs/audits/sample_universe_150_2026-12-27.csv`, SHA256 `d90d65ea5be57cdff60aec53b56136ee67ac3f1cd5ea239b100724e1355c3243`) |

The full per-file size/mtime/SHA256 list is in the JSON manifest copy (and the external backup directory's `manifest.json`). Restore is a straight file copy from the external backup directory; no pre-existing repo files were staged, committed or reverted during Phase 0.

## Backed-up artifact groups (42 files)

| Group | Files | Size | Examples |
|---|---:|---:|---|
| Fundamentals / valuation results | 3 | 4.01 MB | `quarterly_results.csv`, `valuation_scores.csv`, `extended_financials.csv` |
| Shareholding / management | 3 | 6.04 MB | `quarterly_shp.csv`, `holding_trends.csv`, `management_sentiment.csv` |
| Intelligence signals | 14 | 12.78 MB | `key_levels.csv`, `price_momentum.csv`, `technical_indicators.csv`, `fno_intelligence.csv`, `corporate_action_signals.csv`, `corporate_confidence_scores.csv`, `news_signals.csv`, `news_sentiment.csv`, `consensus_scores.csv`, `agm_signals.csv`, `bull_run_probability.csv`, `ml_scores_combined.csv`, `institutional_deal_signals.csv`, `block_bulk_deals.csv` |
| Equity master / corporate actions | 3 | 7.12 MB | `equity_master.csv`, `company_fundamentals_master.csv`, `nse_corporate_actions_derived.csv` |
| Index constituents | 3 | 0.04 MB | `nifty_50_constituents.csv`, `nifty_midcap_150_constituents.csv`, `nifty_smallcap_250_constituents.csv` |
| Pipeline status | 1 | 0.02 MB | `pipeline_status.json` (records `1B_bhavcopy_fno` TIMEOUT) |
| Audit baseline deliverables | 15 | 2.40 MB | see below |

## Key baseline hashes (full list in JSON)

| File | Bytes | SHA256 |
|---|---:|---|
| `data/NSE/results/quarterly_results.csv` | 3,625,837 | `4f462b75fa74b4052dd7394e08ba01d983468b72f6c9bc7c398bbd0fd763dc6c` |
| `data/NSE/results/valuation_scores.csv` | 205,077 | `b8e80189000ecc30177b1f046ebf87874b28bfff65589a97a8041ab7b3fb666d` |
| `data/NSE/results/extended_financials.csv` | 176,768 | `9307dc3477b898e6a2a1637caca1d5cb983c0e5790e8fec43042996f7863af51` |
| `data/NSE/shareholding/quarterly_shp.csv` | 4,398,218 | `360cffe39d1fd78aebb1198e0c265c73713a18a5859861d026a52f818b4198ad` |
| `data/NSE/shareholding/holding_trends.csv` | 1,526,363 | `47c9707c97f682b9518431918aa5ce854cd9a60661b7e0db69cc61650afed366` |
| `data/intelligence/key_levels.csv` | 1,858,079 | `7e4bed941de1b00d1c4d72de013ab1382826dd25afc5e99a017861703e7b8640` |
| `data/intelligence/price_momentum.csv` | 446,815 | `a6fbc61b633e1f19746e11325daafd33145eb40d585028f280f379c773364652` |
| `data/intelligence/corporate_action_signals.csv` | 5,031,006 | `8a68bf7299bd110de366a6d5c3b9ede887c11e27cb9d4e513620537b50848cd0` |
| `data/intelligence/corporate_confidence_scores.csv` | 104,539 | `6a97d7030cb4c5e33b91db199465f94e9ce2c6e54f86beb6f73b2653d45893d1` |
| `data/pipeline_status.json` | 19,951 | `4c521375a2d3e2c982b5d9e26b021bf521bf9399710e61bd84ca6aa5ecf88751` |
| `docs/audits/FINAL_VERDICT_150_STOCKS_2026-12-27.csv` | 20,396 | `d79452dac275859858ec7f6b317ab2eb18685a6c71674656974292b906182323` |
| `docs/audits/all_150_stock_audit_summary_2026-12-27.csv` | 135,793 | `f0b5bbfde4b92aed0a684cc4aedbf43156434e45b5c14635c4c7664d31a17db7` |
| `docs/audits/all_150_stock_audit_checks_2026-12-27.csv` | 1,484,109 | `71d7a6b649aff40db352b2ebe87497faa8a8932e0e593337eb41192e73914e3a` |
| `docs/audits/sample_universe_150_2026-12-27.csv` | 24,236 | `d90d65ea5be57cdff60aec53b56136ee67ac3f1cd5ea239b100724e1355c3243` |
| `docs/audits/FIX_PLAN_AND_RECHECK_2026-12-27.md` | 25,160 | `dcc1edef4b225c741bcf83623df488d8e90bff31e44e892ae7c41a38b0d1cfd4` |
| `docs/audits/FIX_PLAN_TASKS_2026-12-27.csv` (pre-update freeze) | 14,424 | `e4b7c0d50e46981db31b4b209cfd1258d15d2292423644d952dd81d8e2392a55` |
| `docs/audits/FINAL_AUDIT_VERDICT_150_STOCKS_2026-12-27.md` | 12,633 | `589525cbefbcba978738f637e5324cd9676a184e10ff3d0bc93c46c2473982b3` |
| `docs/audits/NSE_MCP_MIGRATION_ASSESSMENT_2026-12-27.md` | 9,842 | `62f4c669f0d7711c80e9dc417ace8c7ac43e40bda4f12877d0fdc714f0c88ab7` |

The tracker (`FIX_PLAN_TASKS_2026-12-27.csv`) is intentionally updated after freeze with Phase 0 completion evidence (FIX-29/FIX-30); the manifest hash above is the frozen pre-update version.

## Audit reproduction cache (not committed)

- Combined offline cache used to reproduce the baseline: `C:\Users\hp\AppData\Local\Temp\opencode\phase0_combined_cache` — 462 files, 58.3 MB (`api_*.json` 150, `ca_*.json` 150, the 150 active `screener_<SYMBOL>.html` pages, plus 12 extra cached Screener files from the audit fetch history: 11 `*.consolidated.html` variants and one saved parsed-json file).
- Cache is external/temporary (too large to commit and contains third-party Screener HTML); `scripts/audit_stock_page.py --mode live` can rebuild it from the local backend + Screener.
- Offline reproduction is read-only: cache file hashes were verified unchanged after a run.

## Retention / rollback

- Keep `D:\Projects\fii-dii-backups\phase0_2026-12-27` (plus the JSON manifest in this repo) until Phase 4 sign-off.
- If any gate fails and rollback is required: stop the pipeline, restore files from the backup directory over the repo paths, restart the backend, and re-run `scripts/audit_stock_page.py --mode offline` against the frozen baseline cache to confirm the baseline state.
- Baseline CSV/MD deliverables in `docs/audits/` are frozen; do not overwrite them during rechecks (Phase 4 writes new `RECHECK_*` files).
