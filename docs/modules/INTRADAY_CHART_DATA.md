# Intraday Chart Data (Broker MCP primary, yfinance fallback)

`GET /api/charts/ohlcv?timeframe=1m|5M|15M|1H` now fetches intraday candles from the
**connected official broker MCP** first, and falls back to **yfinance** only when no broker
MCP is connected or every connected provider fails. Daily+ timeframes (`1D/1W/1M/3M`)
remain on the bhavcopy parquet cache and are unchanged.

Implementation: `engines/broker/mcp_intraday.py` + `backend/routers/charts.py`.
All broker calls go through `mcp_broker.call_readonly_tool` (tool + mode allowlists; no
order/alert/mutating tool is reachable).

## Provider chain (deterministic priority)

| Priority | Provider | Tool contract | Current chart windows | Caps / notes |
|---|---|---|---|---|
| 1 | **Zerodha Kite MCP** (`zerodha-kite`) | `market(mode=search)` → `instrument_token` (cached 6h); `market(mode=historical, interval=minute|5minute|15minute|60minute, from_date, to_date)` | 1m 7d → 1 call; 5M 7d → 1; 15M 60d → 1; 1H 730d → **2** | 60m data CA-adjusted (bonus/split/rights/spinoffs/extraordinary dividends); per-request caps 60/100/200/400 days; 3 historical req/s; OAuth grant max 7 days, no client refresh grant (reconnect when expired). |
| 2 | **INDmoney MCP** (`indmoney`) | `lookup_ind_keys` → `ind_key`; `get_indian_stocks_ohlc` (interval 1-minute…1-month, lookback 1 day–1 year) | 1m/5M/15M fit; 1H capped to 1 year | **Schema-driven** argument mapping from live `tools/list` JSON schema (no guessed contract); tool names are exact allowlisted (`DYNAMIC_MARKET_READ_TOOLS["indmoney"]`). Live verification pending owner connection/scope (`portfolio:read`). |
| 3 | **HDFC Sky MCP** (`hdfc-sky`) | `search` → scrip token; `getCandleData(chartType=MINUTE, series=EQ)` → 1-minute rows; 5M/15M/1H resampled anchored 09:15 IST | 1m 7d → 1 chunk; 5M 7d → 1; 15M 60d → 2; 1H 730d → 24 chunks | 31-day `MINUTE` chunk cap; 429 per-API-key rate limit caution; login + 2FA, server-side session expiry (expired session is marked `requires_reauth` and chart falls back). Fallback broker only. |
| — | **Dhan MCP** (`dhan`) | `historical_data_agent_tool` exists (intraday 1/5/15/25/60 min, API cap 90 days/request) | — | **Not enabled in automatic chain yet:** stored OAuth session expired and was marked `requires_reauth`; account Data API plan was `DEACTIVE` (live quotes via `market_data_agent_tool` need active Data API). Historical agent-tool action/payload schema must be re-verified after reconnect. |
| — | Kotak Neo / Motilal Oswal | `get_quote` only / LTP + EOD only | — | No intraday history; not used. |
| — | Upstox / Groww MCP | Upstox documents account data only; Groww tool list auth-gated | — | Not used; Upstox REST historical API is separate (not MCP). |

### NSE MCP is not an intraday-chart source

Live recheck (2026-12-26) of both official NSE MCP servers (`cm-market` 18 tools,
`nse-bhavcopy` 25 tools) confirmed: no candle/intraday-history tool exists. `cm-market`
serves current-session **snapshots** (LTP/day OHLC/indices/movers/bells), refreshed ~1 min
and **delayed 1–3 minutes** per NSE; `nse-bhavcopy` serves daily EOD OHLCV only. It cannot
provide `1m/5M/15M/1H` historical windows and remains the live cash quote / daily EOD
provider (RSI Cross / heat map), not the intraday chart provider.

## Fallback behaviour

`backend/routers/charts.py::_resolve_intraday_bars`:

1. Try connected & non-`requires_reauth` providers in priority order
   (`KITE > INDmoney > HDFC Sky`). Return the first provider yielding usable bars.
2. If none connected → **yfinance** fallback with `fallback_reason = NO_BROKER_CONNECTED`.
3. If all connected providers fail → **yfinance** fallback with
   `fallback_reason = BROKER_MCP_UNAVAILABLE` (unexpected exceptions use the exception
   class name). Broker failures are logged sanitized and never break the chart.
4. If yfinance also fails, its existing HTTP error (`404/501/502`) is propagated.

Response metadata (intraday only; ignored by older clients):

```json
{
  "symbol": "RELIANCE", "timeframe": "1m", "bars": [], "count": 2625,
  "from": 1797412500, "to": 1798126140,
  "source": "yfinance", "fallback_reason": "BROKER_MCP_UNAVAILABLE"
}
```

A broker-success response has `"source": "broker_mcp"`, `"provider": "zerodha-kite"`,
`"provider_label": "Zerodha Kite MCP"`. The shared chart footer shows the source
(`Zerodha Kite MCP` / `yfinance fallback`) next to bar count.

## Data delay

* Broker MCP data is request/response **snapshots**, not streaming ticks. Official broker
  APIs document authenticated real-time quotes (no 15-minute delay documented); Kite MCP
  help explicitly notes quotes are snapshots; Dhan WebSocket (outside MCP) is 1-second
  event snapshots and its daily historical API is T-1.
* Kite historical data is CA-adjusted and up to date as of request time; HDFC
  `getCandleData` description notes the last candle can be used as LTP (intraday freshness
  unverified live while the session is expired).
* NSE MCP live snapshots are delayed **1–3 minutes** (no tick/order-book).
* Actual seconds-level lag for connected brokers is still to be measured in a market-hours
  session after owner reconnect; until then no numeric broker-latency claim is made.

## Verification (2026-12-26)

* Tests: `tests/test_mcp_intraday.py` (8) + `tests/test_charts_intraday_fallback.py` (6)
  = **14 new tests** cover Kite token caching/chunking/parsing, HDFC token search/8-column
  parsing/31-day chunking/09:15-anchored resampling, INDmoney dynamic schema mapping +
  guard, provider fallback order, no-broker/failed-provider/unexpected-error/yfinance-failure
  paths and endpoint source metadata.
* Regression: existing broker MCP suites (`test_broker_mcp.py`,
  `test_broker_mcp_expanded.py`, `test_broker_security.py`, `test_rest_brokers.py`,
  `test_broker_holdings_portfolio.py`) and `tests/rsi_cross/test_charts_mode.py` pass;
  **61 passed** together (includes the Dhan fresh-DCR-client regression test).
* Live fallback check (no broker connected; HDFC stored session expired):
  `_resolve_intraday_bars("RELIANCE", "1m")` attempted HDFC → marked `requires_reauth`
  → yfinance returned 2,625 bars with `{"source":"yfinance","fallback_reason":"BROKER_MCP_UNAVAILABLE"}`.
* Live broker-success validation (Kite/INDmoney/HDFC candles) requires the owner to
  reconnect a broker in Settings on a trading day.
