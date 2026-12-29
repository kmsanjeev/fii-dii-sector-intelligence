import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { DataControlPage } from '../pages/DataControlPage'

const apiMock = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
const fetchDataStatusMock = vi.hoisted(() => vi.fn())
const fetchRsiCrossStatusMock = vi.hoisted(() => vi.fn())
const streamSseMock = vi.hoisted(() => vi.fn())

vi.mock('../api/client', () => ({
  api: apiMock,
  fetchDataStatus: fetchDataStatusMock,
  getApiErrorDetail: (_err: unknown, fallback: string) => fallback,
  streamSse: streamSseMock,
}))

vi.mock('../api/rsiCross', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/rsiCross')>()
  return { ...actual, fetchRsiCrossStatus: fetchRsiCrossStatusMock }
})

const DATA_STATUS = {
  acquisition: {
    bhavcopy_equity: {
      label: 'Bhavcopy Equity', status: 'OK', records: '7,953 files', coverage: '2024 → 2026',
    },
    rsi_cross: {
      label: 'RSI Cross DuckDB', status: 'OK',
      records: '218 symbols | 249,615 bars', coverage: '2025-12-24 .. 2026-12-24',
    },
  },
  intelligence: {},
}

const PIPELINE_STATUS = {
  state: 'DONE',
  run_id: 'r1',
  started_at: '2026-12-25 00:05:38 IST',
  last_run_at: '2026-12-25 00:33:45 IST',
  current_stage: null,
  current_label: null,
  next_run_ist: '2026-12-25 18:00 IST',
  stages: {
    '1A_bhavcopy_equity': {
      label: 'NSE Equity Bhavcopy Download', status: 'DONE',
      section: 'Daily Acquisition', order: 1, duration_s: 23.8, finished_at: '2026-12-25 00:06:02 IST',
    },
    '1G_rsi_cross': {
      label: 'RSI Cross DuckDB Build (incremental)', status: 'PENDING',
      section: 'Daily Acquisition', order: 2,
    },
    '7B_event_calendar': {
      label: 'Event Calendar + Catalysts', status: 'PENDING',
      section: 'Intelligence Gathering', order: 3,
    },
  },
}

const RSI_STATUS = {
  loaded: true,
  loaded_at: '2026-12-25T00:00:00+00:00',
  db_path: 'data/rsi_cross/rsi_cross.duckdb',
  instruments: 218,
  active_symbols: 218,
  total_bars: 249615,
  cash_symbols: 218,
  snapshot_rows: 436,
  latest_date: '2026-12-24',
  source_fno_latest: '2026-12-24',
  schema_version: 'rsi-cross-1.0',
  mode: 'incremental',
  nifty: { date: '2026-12-24', close: 25280.4, sma200: 24019.26, regime: 'Above SMA200' },
  suspect_drops: [
    { symbol: 'VEDL', date: '2026-04-30', return_pct: -64.7, prev_close: 500, close: 176.5 },
  ],
  warnings: [],
  errors: [],
  last_error: null,
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <DataControlPage />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  fetchDataStatusMock.mockResolvedValue(DATA_STATUS)
  fetchRsiCrossStatusMock.mockResolvedValue(RSI_STATUS)
  apiMock.post.mockResolvedValue({ data: {} })
  apiMock.get.mockImplementation((url: string) => {
    switch (url) {
      case '/pipeline/status':
        return Promise.resolve({ data: PIPELINE_STATUS })
      case '/pipeline/log':
        return Promise.resolve({ data: [] })
      case '/data/running':
        return Promise.resolve({ data: { running: false } })
      case '/data/runs':
        return Promise.resolve({ data: { runs: {} } })
      case '/data/backup/status':
        return Promise.resolve({
          data: {
            target: 'X:\\backup', drive_available: false, last_run: null,
            last_result: 'NEVER_RUN', verified_dirs: [], schedule: 'Weekly, Sunday 08:00 (Task Scheduler)',
          },
        })
      default:
        return Promise.reject(new Error(`unexpected GET ${url}`))
    }
  })
})

describe('DataControlPage functional revamp', () => {
  it('renders every pipeline stage returned by the backend, including RSI Cross and new intelligence stages', async () => {
    renderPage()

    expect(await screen.findByText('RSI CROSS DATA QUALITY')).toBeInTheDocument()
    expect((await screen.findAllByText('NSE Equity Bhavcopy Download')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('RSI Cross DuckDB Build (incremental)').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Event Calendar + Catalysts').length).toBeGreaterThan(0)
    expect(screen.getByText('1/3 stages complete')).toBeInTheDocument()
    expect(screen.getByText('2026-12-24')).toBeInTheDocument()
    expect(screen.getByText('Above SMA200')).toBeInTheDocument()
    expect(screen.getByText('1 flagged')).toBeInTheDocument()
    expect(screen.getByText(/VEDL 2026-04-30/)).toBeInTheDocument()
    expect(screen.getByText('X:\\backup')).toBeInTheDocument()
  })

  it('does not kill running engines when the DataControl page mounts', async () => {
    renderPage()

    await screen.findByText('RSI CROSS DATA QUALITY')
    await screen.findByText(/1\/3 stages complete/)

    expect(apiMock.post).not.toHaveBeenCalledWith('/data/kill')
    expect(apiMock.post).not.toHaveBeenCalled()
    expect(screen.queryByText('F:\\Projects\\fii-dii-backup')).not.toBeInTheDocument()
  })

  it('renders per-engine overall progress with ETA and keeps verbose backfill logs in a side drawer', async () => {
    let push: null | ((msg: Record<string, unknown>) => void) = null
    let resolveStream: null | (() => void) = null
    streamSseMock.mockImplementation((_url: string, onMessage: (msg: Record<string, unknown>) => void) => {
      push = onMessage
      return new Promise<void>((resolve) => { resolveStream = resolve })
    })
    renderPage()
    await screen.findByText('RSI CROSS DATA QUALITY')
    expect(screen.getByTestId('backfill-progress-results_acquisition_full').textContent)
      .toContain('Never run · no data record')

    fireEvent.click(screen.getByTestId('backfill-run-results_acquisition_full'))
    expect(streamSseMock).toHaveBeenCalledWith(
      '/data/run/results_acquisition_full', expect.any(Function), expect.any(AbortSignal),
    )

    const emit = (msg: Record<string, unknown>) => { (push as null | ((m: Record<string, unknown>) => void))?.(msg) }
    act(() => {
      emit({
        type: 'overall_progress', engine: 'results_acquisition_full', state: 'running', pct: 64,
        phase: 'Full backfill: filing windows', phase_index: 1, phases_total: 1,
        done: 11, total: 22, label: 'Q4FY23', unit: 'window', detail: '22 windows',
        elapsed: '07:10', elapsed_s: 430, eta: '02:35', eta_s: 155, eta_clock: '11:47 IST',
      })
      emit({ line: '--- Starting Financial Results ---', engine: 'results_acquisition_full' })
      emit({ type: 'progress', line: 'XBRL Q4FY23:  50%|#####     | 5/10 [00:01<00:01]', pct: 50 })
      emit({ type: 'progress', line: 'Loading prices:  44%|####      | 13/30 [00:01<00:02]', pct: 44 })
      emit({
        type: 'overall_progress', engine: 'results_acquisition_full', state: 'running', pct: 64, sub_pct: 50,
        phase: 'Full backfill: filing windows', phase_index: 1, phases_total: 1,
        done: 11, total: 22, label: 'Q4FY23', unit: 'window', detail: '22 windows',
        elapsed: '07:10', elapsed_s: 430, eta: '02:35', eta_s: 155, eta_clock: '11:47 IST',
      })
    })

    const cell = screen.getByTestId('backfill-progress-results_acquisition_full')
    expect(cell.getAttribute('data-state')).toBe('running')
    expect(cell.textContent).toContain('Window 12 / 22')
    expect(cell.textContent).toContain('Q4FY23')
    expect(cell.textContent).toContain('64%')
    expect(cell.textContent).toContain('ETA 02:35')
    expect(cell.textContent).toContain('Phase 1/1: Full backfill: filing windows')
    expect(cell.textContent).toContain('est. completion 11:47 IST')
    expect(screen.getByTestId('backfill-row-results_acquisition_full').textContent).toContain('RUNNING')

    // Logs render in the side drawer; rows stay compact (no inline log expansion).
    const drawer = screen.getByTestId('backfill-log-drawer')
    expect(drawer.textContent).toContain('--- Starting Financial Results ---')
    expect(cell.textContent).not.toContain('Starting Financial Results')
    expect(screen.getByTestId('backfill-log-lines').textContent).not.toContain('XBRL Q4FY23:  50%|')

    // tqdm batch progress is exposed as cumulative sub-progress batches in the log drawer.
    expect(screen.getByTestId('backfill-sub-progress-results_acquisition_full')).toBeInTheDocument()
    const sub = screen.getByTestId('backfill-sub-progress')
    expect(sub.textContent).toContain('Sub-progress · batches (2)')
    expect(screen.getByTestId('backfill-batch-0').textContent).toContain('XBRL Q4FY23')
    expect(screen.getByTestId('backfill-batch-0').textContent).toContain('50%')
    expect(screen.getByTestId('backfill-batch-1').textContent).toContain('Loading prices')
    expect(screen.getByTestId('backfill-batch-1').textContent).toContain('44%')

    act(() => {
      emit({ type: 'overall_progress', engine: 'results_acquisition_full', state: 'done', pct: 100, elapsed_s: 500, duration: '08:20' })
      emit({ line: 'Results: 100 records', engine: 'results_acquisition_full' })
      emit({ all_done: true })
      ;(resolveStream as null | (() => void))?.()
    })
    await waitFor(() => expect(
      screen.getByTestId('backfill-progress-results_acquisition_full').getAttribute('data-state'),
    ).toBe('done'))
    const doneCell = screen.getByTestId('backfill-progress-results_acquisition_full')
    expect(doneCell.textContent).toContain('100%')
    expect(doneCell.textContent).toContain('took 08:20')
    expect(screen.getByTestId('backfill-run-results_acquisition_full')).toBeInTheDocument()
  })

  it('reattaches to an active backend engine after a page refresh instead of restarting', async () => {
    streamSseMock.mockReturnValue(new Promise(() => {}))
    apiMock.get.mockImplementation((url: string) => {
      if (url === '/pipeline/status') return Promise.resolve({ data: PIPELINE_STATUS })
      if (url === '/pipeline/log') return Promise.resolve({ data: [] })
      if (url === '/data/running') return Promise.resolve({ data: { running: true, engine: 'valuation_15b' } })
      if (url === '/data/runs') return Promise.resolve({ data: { runs: {} } })
      if (url === '/data/backup/status') return Promise.resolve({ data: { target: '', drive_available: false, last_run: null, last_result: 'NEVER_RUN', verified_dirs: [] } })
      return Promise.reject(new Error(`unexpected GET ${url}`))
    })
    renderPage()

    await waitFor(() => {
      expect(streamSseMock).toHaveBeenCalledWith(
        '/data/run/valuation_15b', expect.any(Function), expect.any(AbortSignal),
      )
    })
    expect(screen.getByTestId('backfill-row-valuation_15b').textContent).toContain('RUNNING')
    expect(screen.getByTestId('backfill-log-drawer')).toBeInTheDocument()
  })

  it('marks a running backfill stopped when STOP is pressed', async () => {
    streamSseMock.mockReturnValue(new Promise(() => {}))
    renderPage()
    await screen.findByText('RSI CROSS DATA QUALITY')
    fireEvent.click(screen.getByTestId('backfill-run-shp_acquisition_full'))
    fireEvent.click(screen.getByTestId('backfill-stop-shp_acquisition_full'))
    expect(screen.getByTestId('backfill-progress-shp_acquisition_full').getAttribute('data-state')).toBe('stopped')
  })

  it('shows the last successful run with its past run date when no run is active in this session', async () => {
    apiMock.get.mockImplementation((url: string) => {
      if (url === '/pipeline/status') return Promise.resolve({ data: PIPELINE_STATUS })
      if (url === '/pipeline/log') return Promise.resolve({ data: [] })
      if (url === '/data/running') return Promise.resolve({ data: { running: false } })
      if (url === '/data/runs') {
        return Promise.resolve({
          data: {
            runs: {
              results_acquisition_full: {
                last_run: {
                  engine: 'results_acquisition_full', status: 'failed', source: 'run',
                  started_at: '29 Dec 2026, 10:00 IST', finished_at: '29 Dec 2026, 10:05 IST',
                },
                last_success: {
                  engine: 'results_acquisition_full', status: 'done', source: 'run',
                  started_at: '28 Dec 2026, 21:30 IST', finished_at: '28 Dec 2026, 22:22 IST',
                  duration: '00:52', done: 38, total: 38, unit: 'window',
                },
              },
              valuation_15b: {
                last_success: {
                  engine: 'valuation_15b', status: 'done', source: 'artifact',
                  finished_at: '28 Dec 2026, 21:55 IST', artifact: 'valuation_scores.csv',
                },
              },
            },
          },
        })
      }
      if (url === '/data/backup/status') {
        return Promise.resolve({ data: { target: '', drive_available: false, last_run: null, last_result: 'NEVER_RUN', verified_dirs: [] } })
      }
      return Promise.reject(new Error(`unexpected GET ${url}`))
    })
    renderPage()

    await screen.findByText('RSI CROSS DATA QUALITY')
    await waitFor(() => expect(
      screen.getByTestId('backfill-progress-results_acquisition_full').textContent,
    ).toContain('Last successful run · 28 Dec 2026, 22:22 IST'))
    const resultsCell = screen.getByTestId('backfill-progress-results_acquisition_full')
    expect(resultsCell.getAttribute('data-state')).toBe('last-success')
    expect(resultsCell.textContent).toContain('100%')
    expect(resultsCell.textContent).toContain('took 00:52')
    expect(resultsCell.textContent).toContain('38/38 window')
    expect(screen.getByTestId('backfill-last-attempt-results_acquisition_full').textContent)
      .toContain('Latest attempt failed · 29 Dec 2026, 10:05 IST')

    const valuationCell = screen.getByTestId('backfill-progress-valuation_15b')
    expect(valuationCell.textContent).toContain('Last successful run · 28 Dec 2026, 21:55 IST')
    expect(valuationCell.textContent).toContain('file artifact')
    // Status column falls back to LAST OK when dataset status endpoint has no entry.
    expect(screen.getByTestId('backfill-row-valuation_15b').textContent).toContain('LAST OK')
  })

  it('shows a neutral placeholder instead of a hardcoded backup path when status is unavailable', async () => {
    apiMock.get.mockImplementation((url: string) => {
      if (url === '/pipeline/status') return Promise.resolve({ data: PIPELINE_STATUS })
      if (url === '/pipeline/log') return Promise.resolve({ data: [] })
      if (url === '/data/runs') return Promise.resolve({ data: { runs: {} } })
      if (url === '/data/backup/status') return Promise.reject(new Error('status unavailable'))
      return Promise.reject(new Error(`unexpected GET ${url}`))
    })
    renderPage()

    expect(await screen.findByText('STATUS UNKNOWN')).toBeInTheDocument()
    expect(screen.queryByText('F:\\Projects\\fii-dii-backup')).not.toBeInTheDocument()
  })
})
