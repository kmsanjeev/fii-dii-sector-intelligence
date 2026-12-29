# ADR-025 - RSI Cross Native Integration

Status: Accepted (archive removed after parity, 2026-12-29)
Date: 2026-12-24

## Context

RSI Cross is currently a standalone Flask research terminal at
`D:\Projects\rsi-cross` (`screener_app`) on `127.0.0.1:5000`. It computes
TradingView-style RSI(14) and SMA(14) of RSI crosses for NSE cash equities and
stock futures, with a market-hours-gated live cash layer backed by NSE MCP.

The platform already holds the raw inputs needed to rebuild RSI Cross fresh:
F&O bhavcopy (`data/NSE/bhavcopy/fno`), adjusted equity history
(`data/NSE/nsecache/stock_history`), adjusted equity bhavcopy
(`data/NSE/adjusted_equity`), and raw equity bhavcopy
(`data/NSE/bhavcopy/equity`). It also has auth, the React/Vite AppShell, a
full-page chart (`/fullchart/:symbol` with KLineChart Pro), DataControl and
Settings. On-disk data currently ends 2026-08-19 (F&O) / 2026-08-20 (equity).

Decisions agreed with the owner before Phase 0:

- Build RSI Cross fresh natively inside the platform; do not move or import
  the old rsi-cross app/data. Keep the old repo archived until parity.
- Adopt the parent dark terminal theme.
- User roles are reduced to `admin` + `trader` (`analyst` / `viewer` retired).
- Use one RSI Cross data namespace under the platform; database-first for
  derived data, with strict guardrails before touching raw archives.
- NSE MCP is the research/live-cash provider; broker MCP/REST adapters
  (Dhan, HDFC Sky, Zerodha or other - tested before selection) cover intraday
  candles and portfolio sync.
- Auth hardening (raw `fetch()` calls to axios `api`, 401 handling, AuthGate)
  precedes enabling auth in production.

## Decision

1. **Native module placement (no staging copy):**
   `engines/rsi_cross/` (futures builder, cash loader, indicators, NSE MCP,
   service, store), `backend/routers/rsi_cross.py` (`/api/rsi-cross/*`),
   `frontend/src/pages/rsi-cross/` + `frontend/src/api/rsiCross.ts`,
   `tests/rsi_cross/`, `docs/modules/RSI_CROSS.md`.
2. **Parent theme and shell:** workspace under `/rsi-cross` using existing dark
   tokens/components. Symbol charts reuse `/fullchart/:symbol` (KLineChart Pro)
   with an RSI(14) + SMA(14) of RSI overlay and provider-pluggable chart modes
   (cash live / continuous futures) instead of porting the Flask SVG chart.
3. **Roles:** `VALID_ROLES = ("admin", "trader")`, default role `trader`.
   `analyst` and `viewer` are removed. `init_db()` maps legacy `analyst` rows
   to `trader`; middleware rejects unsupported roles. Saved screens are
   per-user and available to both roles. The platform auth contract stays
   (`/api/auth/login`, Bearer token, `/me`, API keys).
4. **Data namespace:**
   - Inputs (read-only): `data/NSE/bhavcopy/{equity,fno}`,
     `data/NSE/adjusted_equity`, `data/NSE/nsecache/stock_history`.
   - Derived outputs (gitignored): `data/rsi_cross/`
     (`rsi_cross.duckdb`, `cache/`, `saved_screens.sqlite3`, Nifty spot cache,
     NSE MCP cache).
   - Optional tracked snapshot later: `data/intelligence/rsi_cross_signals.csv`.
   Raw inputs remain immutable and are never written by RSI Cross.
5. **Database-first pilot (DuckDB):** RSI Cross derived data (continuous
   futures, bars, indicators, Nifty history, signals) lives in DuckDB, built
   from existing parquet/bhavcopy inputs. Guardrails: versioned schema
   migrations; column/dtype/date contracts; validation before write; atomic,
   idempotent loads; reconciliation vs sources (row counts, date ranges,
   duplicates, nulls); single-writer builder with read-only API connections;
   backup/restore drill before any raw pruning. User/auth and saved-screen
   state stay in SQLite, separate from analytics. Broader processed-data
   migration follows after the pilot, in phases, not as a big-bang.
6. **Provider split:** NSE MCP adapter dependency added
   (`mcp>=1.27.2,<2.0.0`); `nselib` remains a fallback for now. Broker
   MCP/REST adapters become the source for intraday candles and read-only
   Portfolio sync after a timeboxed evaluation. Live refresh is gated to
   equity market hours (09:00-15:45 IST).
7. **Execution phases:**
   - **Phase 0 (this ADR):** roles admin/trader + tests, `mcp` dependency,
     config constants (`RSI_CROSS_DIR`, `RSI_CROSS_CACHE_DIR`, `RSI_CROSS_DB`,
     `RSI_CROSS_SAVED_SCREENS_DB`, `RSI_CROSS_NIFTY_HISTORY`,
     `RSI_CROSS_NSE_MCP_CACHE_DIR`), `.gitignore` for `data/rsi_cross/`, docs
     and registry entry.
   - **Phase 1:** continuous futures builder, cash loader, indicators (RSI(14)
     + SMA(14) of RSI, crosses, gap, RSI change, cross age, volume delta, 52W
     position), DuckDB store, NSE MCP provider, refresh stage, tests.
   - **Phase 2:** dark React workspace (`/rsi-cross`) with cash + futures
     screener, saved screens, CSV export, market-hours-gated refresh, and
     `/fullchart/:symbol` RSI modes/indicator.
   - **Parallel spike:** broker MCP/REST test candidates for intraday candles
     and read-only portfolio sync.
   - **Phase 3:** DataControl / Settings / Portfolio revamp, raw-fetch -> axios
     migration, 401 handling + AuthGate, then enable auth in production.

## Consequences

- RSI Cross uses platform auth, users, admin and data controls; Flask login,
  CSRF, admin, profile and templates are retired rather than ported.
- Platform `daily_refresh` / DataControl must schedule the futures builder,
  Nifty fetch and NSE MCP warm-up; stale cache is served with a warning.
- Stored data must be refreshed before signal evaluation (current snapshot
  ends 2026-08-20).
- Enabling `VEDA_AUTH_ENABLED` remains blocked until Phase 3 auth hardening
  is complete.

## Addendum (2026-12-29)

Native RSI Cross parity is complete (Phases 0-3 + CA data-quality + auth hardening).
The old archived standalone repository `D:\Projects\rsi-cross` was deleted on
2026-12-29, reclaiming 2.66 GB on `D:`. The native module (`engines/rsi_cross/`,
`backend/routers/rsi_cross.py`, frontend `/rsi-cross`, `data/rsi_cross/`) is the
sole authoritative implementation; the historical context above is preserved.
