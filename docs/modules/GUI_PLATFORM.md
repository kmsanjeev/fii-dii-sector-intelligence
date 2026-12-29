# GUI PLATFORM
## Capital Flow Intelligence Platform | Updated 2026-12-29

---

# Module Overview

15-page React application. Dark terminal aesthetic (#0A0D14). Score-first layout.
Users understand market conditions within 3 seconds of opening the app.

---

# Status: COMPLETE 100% (Phase 11 + CH extensions)

Phase 11 delivered all core pages. Subsequent phases added:
- Phase CH: KLineChart Pro full-page chart (/fullchart/:symbol)
- Phase TI: Technical indicator redesign (RSI/MACD/ATR/BB/OBV/ADX card)
- Phase SH: 8-score header panel + 5-quarter shareholding trend cards
- Phase UI-S: Sectors relative score + FII regime badge + Social Pulse card fix

---

# Stack

| Layer | Technology |
|-------|-----------|
| Framework | React 18 + TypeScript + Vite |
| Styling | Inline styles (dark design system via C.* tokens) + Recharts |
| State | Zustand (global: regime, selected sector/symbol) |
| Data Fetching | TanStack Query v5 (auto-refetch every 5 min) |
| Routing | React Router v6 |
| Charts (flows) | Recharts (area, bar, treemap) |
| Charts (OHLCV) | KLineChart Pro v0.1.1 (klinecharts v9.8.12 core) |
| Backend | FastAPI + Uvicorn (port 8001, Phase 10) |
| WebSocket | Regime/sector push updates |

---

# Design System

Colors (C.* token object defined in each page):
- Background: #0A0D14 (dark terminal)
- Surface: #141720
- Border: #1E2332
- Score gradient: red (0) -> amber (40) -> green (65) -> emerald (80+)
- Text minimum: 10px enforced across all pages (typography audit 2026-07-08)

Components:
- ScoreGauge: circular 0-100 score ring with color gradient
- ScoreChip: compact label + value chip for 8-score header panel
- FlowCard: participant score with trend direction
- CapFlowBadge: STRONG_CANDIDATE / EMERGING / WATCHLIST pill
- RegimeBanner: NEUTRAL/DISTRIBUTION/ACCUMULATION header strip
- SectorTile: sector name + combined_score + rotation_signal + relative rank
- AstroSignalCard: planet chips, retrograde warning, sector astro signals
- KundliCard: 6-tab Vedic chart UI (Overview/Planets/Houses/Dasha/Gann/Report)
- TradeIntelligenceCard: 7-factor entry/exit synthesis (Phase B)

---

# Pages

| Page | Route | Status | Notes |
|------|-------|--------|-------|
| Dashboard | / | COMPLETE | Regime, top sectors, top stocks, Social Pulse, participant bars |
| Trade Desk | /trade-desk | COMPLETE (Paper Only) | Today's Futures Playbook, NSE MCP live-price dot, Paper Book (costs/guards/EOD journal), Replay/Backtest Lab |
| Sectors | /sectors | COMPLETE | Treemap heatmap, rotation table, relative cross-sectional score, FII regime badge |
| Sector Detail | /sectors/:id | COMPLETE | Sector drill-down, constituent stocks, flow history |
| Stocks | /stocks | COMPLETE | 2441-symbol table, 15 filters, sort, pagination |
| Stock Detail | /stocks/:symbol | COMPLETE | 8-score panel, 6 tech indicator layers, 5-quarter SHP, KundliCard, AstroCard, TradeCard |
| Participant | /participant | COMPLETE | FII/DII/PRO/CLIENT timeline, conviction bars, smart money divergence |
| Corporate | /corporate | COMPLETE | Deal table, event calendar, confidence heatmap |
| Chat | /chat | COMPLETE | WebSocket, markdown, tool-use citations, Kundli tool |
| Portfolio | /portfolio | COMPLETE | Dashboard first tab (per-account broker gizmos), per-account books, unified Cash/MTF holdings + F&O card, manual ledger fallback |
| Backtest | /backtest | COMPLETE | 3 strategies, 5 horizons, Sharpe (Phase 21) |
| Broker | /broker | COMPLETE | Multi-broker read-only sync, positions, per-account tabs, broker logos |
| Research | /research | COMPLETE | Screener, comparator, notes (Phase 23) |
| Execution | /execution | COMPLETE | Risk engine, paper/live orders, signal recommender (Phase 24) |
| Admin | /admin | COMPLETE | Themed Admin Console: users, API keys, auth config, Veda access, research & empirical intake |
| Full Chart | /fullchart/:symbol | COMPLETE | KLineChart Pro: 30+ indicators, drawing tools, VWAP/ST/HMA/VOLMain, watchlist, settings panel |

---

# Full Chart Page (/fullchart/:symbol)

Built in Phase CH. Rendered outside AppShell (full-viewport, no sidebar).

**Library:** KLineChart Pro v0.1.1 + klinecharts v9.8.12
**Datafeed (OurDatafeed):**
- searchSymbols: /charts/symbols?q= with debounce
- getHistoryKLineData: /api/stocks/{symbol}/ohlcv?tf=&limit=
- subscribe/unsubscribe: 60s polling interval for live data

**Timeframes:** 5M / 15M / 1H / 1D / 1W / 1M / 3M

**Custom Indicators (frontend/src/indicators/customIndicators.ts):**
- VWAP: session-resetting at UTC date boundary; IndicatorSeries.Price
- Supertrend(7,3): Wilder ATR; teal bull / red bear with null gaps for segment coloring
- HMA(9): Hull MA via double WMA; lag-reduced smooth line
- VOLMain: canvas draw() on price pane; 20% bottom zone bars; returns true from draw()
- CorpActions: triangle markers (D/B/S/R/X) at bar bottom; module-level store populated
  via setCorpActions(actions) after chart init; fetched from /api/stocks/{sym}/corp_actions
- AlertLines: horizontal dashed lines at user alert prices via yAxis.convertToPixel(price);
  orange badge label on right edge; module-level store via setAlertPrices(prices)

**Settings Panel:** candle type (6 types incl. Up/Dn Hollow), colors, grid, font, axes, Y-axis scale (Normal/Percentage/Log), crosshair, main/sub indicator toggles (setStyles())

**Watchlist Panel:** localStorage cfip-wl; multi-list; LTP + abs change + change% (60s poll);
  multi-symbol add (space/comma/newline delimiters); autocomplete with arrow key nav

**Timezone:** Asia/Kolkata (fixed from UTC in v4.26.0)

**Datafeed pagination:** from/to Unix ms -> from_date/to_date YYYY-MM-DD for daily+ bars

**Known Library Bugs Worked Around:**
- Pro v0.1.1 CSS: `var(---klinecharts-pro-text-color)` (3 dashes) -> inject override CSS on mount
- Pro v0.1.1 input: binds "change" event not "input" -> SymbolSearchBar component in top bar
  with debounced API search and full keyboard navigation (independent of Pro's internal search)

---

# Directory

```
frontend/
  src/
    indicators/
      customIndicators.ts      <- VOLMain, VWAP, Supertrend, HMA (side-effect import)
    pages/
      Dashboard.tsx            <- Social Pulse, heatmap, participant bars
      Sectors.tsx              <- Treemap, rotation table, FII badge, relative score
      SectorDetailPage.tsx
      StocksPage.tsx           <- 2441-symbol screener, 8-score panel
      StockDetailPage.tsx      <- Full stock detail, 8-score header, SHP trends
      FullChartPage.tsx        <- KLineChart Pro, OurDatafeed, WatchlistPanel, SymbolSearchBar
      ParticipantPage.tsx
      CorporatePage.tsx
      ChatPage.tsx
      PortfolioPage.tsx
      BacktestPage.tsx
      BrokerPage.tsx
      ResearchPage.tsx
      ExecutionPage.tsx
      AdminPage.tsx
    api/
      client.ts                <- All API types + axios; /api/stocks/{symbol} returns 8-score fields
    components/
      TradeIntelligenceCard.tsx
    App.tsx                    <- Routes; /fullchart renders outside AppShell
  package.json                 <- klinecharts@9.8.12, @klinecharts/pro@0.1.1
  vite.config.ts
```

---

# Dependencies

- Phase 10 (FastAPI Backend) must be running on port 8001
- Node.js 18+ required
- KLineChart Pro requires: `npm install klinecharts @klinecharts/pro`


---

# 2026-12-28 UI DELIVERY UPDATE

## Portfolio dashboard & uniform holdings

- Portfolio `/portfolio` defaults to a **Dashboard** tab with an independent gizmo for each
  connected broker account in connection sequence: broker logo, broker + initials, current
  value, unrealized P&L, invested, holdings count, Cash/MTF split, F&O count, top holdings
  weight bars and `Open book ->`.
- One book tab follows per connected account; tabs show broker logo + short code + counts.
- Primary **Ledger** tab was removed from the tab bar. Manual ledger/CSV import remains
  available via Dashboard → `Open manual ledger` for non-API brokers/manual lots.
- Unified holdings/MTF table with `Product` column (`Cash`/`MTF`) and independent
  `F&O POSITIONS` card; sortable headers; `Long SL`, `Target 1`, `Target 2` columns.
- Local broker logos in `frontend/public/broker-logos/` + `BrokerLogo` component fallback;
  rendered in Portfolio tabs/gizmos, Broker page tabs and Settings broker rows.

## Settings hub

- `/settings` redesigned as a sectioned settings hub: overview rail (API status, datasets,
  auth, broker coverage) + left sidebar:
  - INTEGRATIONS: Broker Integration (default), Market Data Providers, AI Provider Chain
  - PLATFORM: Platform & Session, Data & Notes
  - ADMINISTRATION: Admin Console link for admin/local mode.
- Broker Integration keeps the alphabetical top-12 broker catalog with filters/search,
  expandable connect/manage panels and multi-account UI (initials, account list, Rename /
  Reconnect / Disconnect, Incognito guidance + copy link).

## Admin Console, Research & Empirical

- `/admin` rebuilt in the compact dark template: header/access pills, overview strip,
  grouped sidebar navigation, themed Users/API Keys/Auth Config/Veda Access/My Password
  panels; Research and Empirical Cases live inside the same shell.
- Research Control Centre uses template cards, compact metric tiles, sub-tab strip
  (Dashboard, Missions, Runs, Approval Queue, Contradictions, Knowledge Gaps, Sources,
  Research History, Schedules, Analytics), responsive auto-fit layouts.
- Empirical Intelligence / Case Intake uses grouped Single Case sections (Case identity,
  Birth data, Event, Source, Cutoffs), header counters, staged bulk-import preview metric
  cards, dark tables and consistent pills/buttons.

## Login, auth & theming

- `/login` is now a split desk-paper screen modeled on RSI Cross: dark left visual
  (brand, dateline, headline, copy, flow chart graphic, metadata) and warm right paper
  panel with sign-in form, show/hide password toggle, alert and footer notes. Fonts copied
  to `frontend/public/fonts/` (Instrument Sans, IBM Plex Mono).
- Topmost regime status line (`NEUTRAL / Smart Money / FII Conv`) carries an icon-only
  login action at the far right aligned above the Veda button (36px slot, 16px right margin,
  min-height 30px); uses transparent animated 3D avatar
  `frontend/public/icons/user-3d-motion.svg` at 26x26 with wave gradient, flowing wave
  ribbons and hover zoom-in `.login-avatar-link`.
- Global `select` dark theming (`color-scheme: dark` + option colors) fixes white-on-white
  native option text that was visible only on hover.
- Local/dev auth-disabled mode allows signing in with an existing local account to switch
  roles/preview Admin Console; AuthGate preserves the locally stored session while
  enforcement is off. Production auth semantics unchanged.

## Verification

- `frontend/src/test/AdminPage.test.tsx` added (2 passed); Settings/Portfolio/Broker 25
  passed; Research/Empirical 5 passed; Auth/Route 21 passed (broader run 38 passed).
- `npx tsc -b` clean; `vite build` passed.

---

# 2026-12-29 TRADE DESK UI DELIVERY UPDATE

- **Trade Desk (`/trade-desk`)** nav entry and page: Build Playbook card with
  capital/risk/candidates inputs and context chips (regime, Smart Money, Tech,
  F&O, universe/long/short counts); LONG/SHORT plan cards with trigger, entry
  zone, stop, T1 1.5R/T2 2.5R, lot/qty, risk budget, 1-lot risk, rationale,
  invalidation and PAPER ONLY warnings.
- **Live price:** first metric on each plan card; NSE MCP cm-market quote with
  only a glowing green dot (live current session) or red dot (market closed);
  verbose source/trigger/% text removed; quotes poll every 10s.
- **Paper Book panel:** guards strip (open/trades/risk/day P&L/cutoff/kill
  switch), summary tiles, open/armed table (MTM/R, price source, Refresh
  prices/Close/Cancel), closed table (net P&L/R + costs), Save EOD journal button.
- **Replay / Backtest Lab panel:** coverage chips, Run 5m replay button, replay
  summary metrics, replay trade table, honest empty-store message, REPLAY ONLY
  badge; never writes the live Paper Book.
- Tests: `frontend/src/test/FuturesPlaybookPage.test.tsx` 9 passed (live dot,
  closed dot, paper lifecycle, guards/costs/journal, replay lab); `npx tsc -b`
  clean; `vite build` passed.
