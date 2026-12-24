# RSI CROSS

## Project

FII/DII Capital Flow Intelligence Platform

---

# Module Overview

Native research module rebuilding the standalone RSI Cross Screener inside the
platform. It computes TradingView-style RSI(14) and SMA(14) of RSI and detects
crosses for NSE cash equities and stock futures (EOD + live cash snapshot).

The old Flask terminal (`D:\Projects\rsi-cross`) remains archived as a
reference until feature parity; no old app code or data is imported.

---

# Status

FOUNDATION COMPLETE - Phase 0 (2026-12-24)

| Phase | Scope | Status |
|-------|-------|--------|
| Phase 0 | Roles admin/trader, `mcp` dependency, config/data namespace, `.gitignore`, ADR-025, registry | DONE |
| Phase 1 | `engines/rsi_cross/`: futures builder, cash loader, indicators, DuckDB store, NSE MCP provider, refresh stage, tests | NEXT |
| Phase 2 | Dark React workspace `/rsi-cross`, saved screens, CSV, `/fullchart/:symbol` RSI modes/overlay | PLANNED |
| Spike | Broker MCP/REST evaluation (Dhan, HDFC Sky, Zerodha, others) for intraday + portfolio read-only sync | PLANNED |
| Phase 3 | DataControl / Settings / Portfolio revamp + auth hardening (raw fetch -> axios, 401, AuthGate) | PLANNED |

---

# Architecture (ADR-025)

- Native placement in platform layers: `engines/rsi_cross/`,
  `backend/routers/rsi_cross.py`, `frontend/src/pages/rsi-cross/`,
  `frontend/src/api/rsiCross.ts`, `tests/rsi_cross/`.
- Parent dark theme and AppShell; charts reuse `/fullchart/:symbol`
  (KLineChart Pro) with an RSI(14) + SMA(14) overlay instead of a second chart
  implementation.
- Research-only semantics: no broker orders, no secrets in logs/responses.
- Live refresh is gated to equity market hours (09:00-15:45 IST); stale cache
  is served with a warning outside market hours or on provider failure.

---

# Data Contract

## Inputs (existing platform data, read-only)

| Dataset | Location | RSI Cross use |
|---------|----------|---------------|
| F&O bhavcopy (legacy + UDiFF) | `data/NSE/bhavcopy/fno/YYYY/fo_YYYYMMDD.csv` | Continuous stock futures, OI, roll, expiry, lot size |
| Adjusted equity history | `data/NSE/nsecache/stock_history/<SYMBOL>.parquet` | Cash RSI series, Chg 1D/5D, volume delta, 52W range |
| Adjusted equity bhavcopy | `data/NSE/adjusted_equity/YYYY/` | Richer cash fallback (delivery, VWAP, turnover) |
| Raw equity bhavcopy | `data/NSE/bhavcopy/equity/YYYY/` | Cash source / reconciliation |
| Sector / theme tags | `data/NSE/equity_master/` | Universe labels |

## Derived outputs (`data/rsi_cross/`, gitignored)

| Path | Purpose |
|------|---------|
| `data/rsi_cross/rsi_cross.duckdb` | Derived DuckDB store: continuous futures, bars, indicators, Nifty history, signals |
| `data/rsi_cross/cache/` | Nifty spot history (`nifty50_daily.parquet`) and rebuildable caches |
| `data/rsi_cross/cache/nse_mcp/` | NSE MCP live/history cache |
| `data/rsi_cross/saved_screens.sqlite3` | Per-user saved screens (SQLite, separate from analytics DB) |

Config constants live in `engines/common/config.py`: `RSI_CROSS_DIR`,
`RSI_CROSS_CACHE_DIR`, `RSI_CROSS_DB`, `RSI_CROSS_SAVED_SCREENS_DB`,
`RSI_CROSS_NIFTY_HISTORY`, `RSI_CROSS_NSE_MCP_CACHE_DIR`.

## Database guardrails (DuckDB pilot)

- Raw archives stay immutable and are never written by RSI Cross.
- Versioned schema migrations; explicit column/dtype/date contracts.
- Validation before write; atomic, idempotent loads.
- Reconciliation vs sources: row counts, min/max dates, duplicates, nulls.
- Single-writer builder process; API reads via read-only connections.
- Backup/restore drill before any raw archive pruning.
- User/auth and saved-screen state stay in SQLite, not the analytics DB.

---

# Roles (Admin + Trader)

| Capability | Admin | Trader |
|------------|-------|--------|
| View RSI Cross workspace, screener, charts, lookup | Yes | Yes |
| Export CSV | Yes | Yes |
| Live refresh polling (market-hours gated) | Yes | Yes |
| Save/delete own saved screens | Yes | Yes |
| Platform user management, API keys, auth config | Yes | No |
| DataControl pipeline / backups / Settings | Yes | No |

`analyst` and `viewer` are retired. `init_db()` maps legacy `analyst` rows to
`trader`; middleware rejects unsupported roles. `VALID_ROLES` lives in
`backend/auth/store.py`.

---

# Planned Layout

```text
engines/rsi_cross/
  futures_builder.py   # F&O bhavcopy (legacy + UDiFF) -> continuous futures + OI/roll
  cash_loader.py       # stock_history parquet reader
  indicators.py        # RSI(14), SMA(14) of RSI, crosses, gap, RSI Chg, cross age
  nse_mcp.py           # NSE MCP live quotes / daily history / cash pulse
  service.py           # screener, dashboard, pulse orchestration
  store.py             # DuckDB derived store + saved screens
backend/routers/rsi_cross.py   # /api/rsi-cross/* (require_auth)
frontend/src/pages/rsi-cross/  # dark workspace + symbol views
frontend/src/api/rsiCross.ts   # axios api client
tests/rsi_cross/               # unit + reconciliation tests
```

---

# Phase 0 Checklist

- [x] Roles narrowed to `admin` + `trader`; store/router/middleware validation
- [x] Legacy `analyst` -> `trader` migration in `init_db()` + tests
- [x] Admin UI role dropdowns and AppShell badge maps updated
- [x] `mcp>=1.27.2,<2.0.0` added to `requirements.txt`
- [x] RSI Cross config constants + directories in `engines/common/config.py`
- [x] `data/rsi_cross/` added to `.gitignore`
- [x] ADR-025 + module registry entry + changelog
- [ ] Phase 1: futures builder, indicators, DuckDB store, NSE MCP adapter
- [ ] Phase 2: React workspace + chart modes
- [ ] Phase 3: DataControl/Settings/Portfolio revamp + auth hardening

---

# References

- `docs/decisions/ADR-025-RSI-Cross-Native-Integration.md`
- `docs/governance/MODULE_REGISTRY.md` (Module 20)
- `docs/governance/CHANGELOG.md`

---

# Review Protocol (standing, after every phase)

Every phase hand-off will include a review pack with:

1. Branch, scope, and proof that unrelated dirty files were untouched.
2. Diff summary by area (file, purpose, risk).
3. Data/contract/migration changes and guardrail checks.
4. Verification evidence: exact commands, observed results, and anything not run.
5. Rollback notes and stale-cache/failure behavior.
6. Open decisions needed before the next phase.
7. Step-by-step reviewer checklist with expected outputs and sign-off; commits
   must stage only phase paths (never `git add -A` while unrelated dirty files
   exist).
