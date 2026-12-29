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
