import { render, screen } from '@testing-library/react'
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

  it('shows a neutral placeholder instead of a hardcoded backup path when status is unavailable', async () => {
    apiMock.get.mockImplementation((url: string) => {
      if (url === '/pipeline/status') return Promise.resolve({ data: PIPELINE_STATUS })
      if (url === '/pipeline/log') return Promise.resolve({ data: [] })
      if (url === '/data/backup/status') return Promise.reject(new Error('status unavailable'))
      return Promise.reject(new Error(`unexpected GET ${url}`))
    })
    renderPage()

    expect(await screen.findByText('STATUS UNKNOWN')).toBeInTheDocument()
    expect(screen.queryByText('F:\\Projects\\fii-dii-backup')).not.toBeInTheDocument()
  })
})
