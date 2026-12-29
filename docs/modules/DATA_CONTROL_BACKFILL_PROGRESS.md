# Data Control — Backfill Overall Progress & UI Redesign

## Purpose

Backfill engines run as subprocesses streamed through `GET /api/data/run/{engine}` (SSE,
`backend/routers/data_ops.py`). tqdm bars only describe one internal batch, so Data Control
needs a per-engine **overall** progress bar with phase, ETA and estimated completion time —
while keeping table rows compact and moving verbose logs into a side drawer.

## Progress protocol

1. Engines call `emit_progress(...)` from `engines/common/run_progress.py`, which prints one
   ASCII/JSON line to stdout and flushes:

   ```
   @@ENGINE_PROGRESS@@ {"phase":"Full backfill: filing windows","phase_index":1,"phases_total":1,"done":11,"total":22,"label":"Q4FY23","unit":"window","detail":"22 windows"}
   ```

   Allowed keys: `phase`, `phase_index`, `phases_total`, `done`, `total`, `label`, `unit`,
   `detail`, `pct`, `state`.

2. The SSE reader recognizes the marker prefix before tqdm/plain-line parsing, so markers
   never leak into the log drawer. tqdm progress lines (`type:"progress"`) are parsed as
   before and also forwarded to the tracker.

3. `EngineProgressTracker` (in `data_ops.py`) aggregates:
   * overall % = `((phase_index - 1) + phase_fraction) / phases_total * 100`
   * `phase_fraction` = `(done + tqdm_fraction) / total` when the phase has a unit `total`
     (tqdm refines the current unit); otherwise tqdm fraction of the phase.
   * Overall percentage is monotonic (never moves backwards) during a run.
   * ETA: `elapsed * (100 - pct) / pct` once `pct > 0` and elapsed ≥ 1 s; also emits
     `eta_clock` (`HH:MM IST`) and on completion `duration` (`MM:SS`).

4. `_run_engine_sse` emits SSE frames:

   ```json
   {"type":"overall_progress","engine":"results_acquisition_full","state":"running","pct":64.0,
    "phase":"Full backfill: filing windows","phase_index":1,"phases_total":1,
    "done":11,"total":22,"label":"Q4FY23","unit":"window","detail":"22 windows",
    "elapsed_s":430,"elapsed":"07:10","eta_s":155,"eta":"02:35","eta_clock":"11:47 IST","duration":null}
   ```

   States: `running` → `done` (exit code 0, pct 100) | `failed` (non-zero exit / launch
   error) | `stopped` (user kill / newer run). `GET /api/data/run/pipeline_backup` is now
   accepted by route validation (it was handled by the runner but rejected before).

## Instrumented engines

| Engine key(s) | Phases / work units |
|---|---|
| `results_acquisition`, `results_acquisition_full` | `Filing windows` (window `done/total`, label = quarter) + yfinance fallback phase |
| `shp_acquisition`, `shp_acquisition_full` | `Quarterly windows` (quarter `done/total`) |
| `extended_financials_15b`, `extended_financials_15b_backfill` | `Filing windows` → `Aggregate metrics` → `yfinance balance sheet` (3 phases) |
| `valuation_15b` | `TTM aggregation` → `Loading prices` → `Scoring & saving` (3 phases) |
| `stock_history_full` (and incremental) | `Reading bhavcopy batches` (batch `done/total`) → `Writing symbol cache` (symbol `done/total`) |

## Frontend behavior (`frontend/src/pages/DataControlPage.tsx`)

* Full-width dense layout (`DataControlPage.css`): top row = Platform Health + RSI Cross Data
  Quality side-by-side (stack < 980px), then Daily Pipeline, Backfill, Data Backup cards.
* Backfill table columns: Engine, Description, Status, Records, Coverage, Overall progress /
  ETA, Action. Long coverage lists (e.g. 24–67 quarter labels) collapse to
  `Q1FY22 … Q4FY26 (24)` with the full text in `title`.
* Running row shows headline (`Window 12 / 22 · Q4FY23`), `pct%`, `ETA mm:ss`, amber gradient
  bar, and sub-line `Phase i/n: phase · elapsed elapsed · est. completion HH:MM IST · detail`.
* Idle rows mirror `/api/data/status` (`Idle · data present` 100% ready) and never invent a
  run duration; completed rows in the session show `took MM:SS` and dataset records/coverage.
* Logs open in a fixed right-side drawer (`backfill-log-drawer`, `backup-log-drawer`) with a
  mini overall progress bar; tqdm batch lines are not appended to the drawer. Rows stay
  compact. STOP aborts the stream, calls `POST /api/data/kill` and marks the row `stopped`.

## Tests

* `tests/test_data_ops_progress.py` — marker round-trip, window-phase aggregation + tqdm
  refinement + ETA/duration, 3-phase tqdm-only phases, failure state, tqdm-only fallback,
  clock formatting, `pipeline_backup` route, and a real subprocess SSE test asserting
  monotonic `overall_progress` frames and no marker leakage.
* `frontend/src/test/DataControlPage.test.tsx` — overall progress + ETA + side drawer; STOP
  marks stopped; existing pipeline/RSI/backup assertions preserved.

---

## 2026-12-28 — Price-Series Backfill

- Backfilled 2026 raw + adjusted bhavcopy for REIT/InvIT coverage (252 sessions) and
  19 trust parquet histories so `RR`/`IV` series are available to price momentum,
  technical, key levels, bull-run, ML and portfolio overlays.
- The same day, pipeline run `20261227_211645` reported 56/56 stages DONE.
- Pending: full-universe and older-history backfill beyond current coverage remains open.


---

## 2026-12-28 — Resumable Valuation Run, Parallel Phases, Reattach & Batch History

- **Valuation engine phases are dependency-aware:** phases 1 (Loading prices) and 2
  (TTM aggregation) now overlap/parallelize across symbol chunks (up to 8 TTM workers,
  price loading 12 workers with single-read parquet schema lookup). Phase 3
  (Scoring & saving) still waits for complete prices + TTM (P/E 90th percentile is
  cross-sectional); true all-three parallel is not possible without changing semantics.
- **Checkpoint/resume:** `valuation_15b` writes
  `data/cache/valuation_engine_checkpoint.json` per completed price symbol / TTM chunk
  (throttled ~25 symbols or 5 s). Re-running after stop/crash/backend restart resumes
  remaining symbols; checkpoint is invalidated if results/extended/corporate-action inputs
  change or after 24 h, and removed after successful save.
- **Page refresh reattach:** backend Data Control runner now runs engines in a durable
  background worker with event history + subscribers. A browser refresh no longer stops
  or restarts the engine; `GET /api/data/running` reports active engine and the frontend
  reattaches to `GET /api/data/run/{engine}` which replays history. Clicking Run for the
  same active engine also attaches instead of killing it.
- **Progress:** `EngineProgressTracker` emits `sub_pct`; valuation emits incremental
  `done`/`total` markers (`keep_sub`) so overall progress advances during price/TTM
  phases. `DataControlPage` retains a cumulative list of tqdm batch progress meters in
  the log window (completed batches stay above subsequent ones) and the table row shows
  a thin sub-progress bar.
- **Verification:** `tests/test_data_ops_progress.py` passed (7), `DataControlPage.test.tsx`
  6 passed (including reattach test), `npx tsc -b` clean, `vite build` passed.

---

## 2026-12-29 - Current Backfill / Data Control Status

- **Last successful runs surfaced by `/api/data/runs` (artifact fallback):** results full
  `28 Dec 2026, 22:22 IST`, valuation `21:55`, extended financials `18:17`, shareholding
  `18:23`, stock history manifest `13:32`; failed attempts preserve prior last success.
- **`results_acquisition_full`:** running/resumed under checkpoint/resume after the
  29 Dec 20:00 IST backend restart (PID 12316 on `:8001`); checkpoint windows are
  preserved across restarts and XML/bhavcopy caches reused.
- **Data Control UI:** shows `Last successful run · <past date/time IST>`, duration,
  records/coverage and failed-attempt warnings; never-run rows show `Never run · no data
  record`; status fallback `LAST OK`; `/api/data/status` cached ~0.4s after optimization.
- **Trade Desk / Paper Book additions (2026-12-29):** Paper Book EOD snapshots go to
  `data/execution/playbook_paper_journal.json`; replay results to
  `data/execution/playbook_replay_last.json`; replay/intraday bar store is
  `data/intraday/futures/<SYMBOL>/<interval>.parquet` (HDFC Sky connected 2026-12-29:
  backfill completed 19:21 IST for all **218 F&O symbols, 5m, 93 calendar days:
  993,011 bars, 26 MB, 217 symbols at 63 sessions + ICICILIFE 46, `failed=0`**
  after manual M&M/GVT&D recovery via URL-encoded `&`; script
  `scripts/backfill_intraday_5m.py`; progress `data/execution/intraday_backfill_progress.json`,
  log `logs/intraday_backfill_5m.log`; real futures contract bars + OI still pending).
  Full 218-symbol replay is negative (-0.063R expectancy, PF 0.85) — not validated.
  These are separate from Data Control backfill runs.
- **Pending backlog unchanged:** full-universe/older-history backfill beyond current
  coverage, migration of remaining file-backed `data/NSE/bhavcopy/**` and
  `data/NSE/adjusted_equity/**` into PostgreSQL, and data-quality/fundamental follow-ups.
- **Docs/cleanup:** old standalone `D:\Projects\rsi-cross` archive deleted (2.66 GB freed
  on `D:`, zero project files remain); native RSI Cross uses platform `data/rsi_cross/`.
