import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { RsiCrossDashboardPage } from '../pages/rsi-cross/DashboardPage'
import {
  fmtNum, fmtPct, fmtVol, isEquityMarketOpen, savedSummary, suspectMap, suspectTitle,
} from '../pages/rsi-cross/shared'
import * as rsiApi from '../api/rsiCross'

vi.mock('../api/rsiCross', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/rsiCross')>()
  return {
    ...actual,
    fetchRsiCrossStatus: vi.fn(),
    fetchRsiCrossDashboard: vi.fn(),
    fetchRsiCrossCashPulse: vi.fn(),
    fetchRsiCrossScreens: vi.fn(),
    lookupRsiCrossSymbol: vi.fn(),
  }
})

const NIFTY = { date: '2026-12-24', close: 25280.4, sma200: 24019.26, regime: 'Above SMA200' }

function row(overrides: Record<string, unknown> = {}) {
  return {
    symbol: 'ADANIGREEN', slug: 'ADANIGREEN', universe: 'F&O Stock Futures', sector: 'POWER', theme: 'T',
    timeframe: '1D', date: '2026-12-24', close: 100, change_1d_pct: 2.5, change_5d_pct: 4.1,
    volume: 120000, volume_change_pct: 10, rsi: 55.5, rsi_ma: 50.2, rsi_gap: 5.3, rsi_change: 1.2,
    cross_up: true, cross_dn: false, signal: 'Crossed up', signal_key: 'cross_up', trend: 'Above',
    trend_key: 'above', last_cross: 'up', bars_since_cross: 0, oi: 1000000, oi_change_pct: 2.2,
    oi_roll: false, high_52w: 120, low_52w: 80, pos_52w: 50, nifty_regime: 'Above SMA200',
    nifty_close: 25280.4, nifty_sma200: 24019.26, bars_count: 230, live_used: false,
    ...overrides,
  }
}

function setupMocks() {
  vi.mocked(rsiApi.fetchRsiCrossStatus).mockResolvedValue({
    loaded: true, loaded_at: '2026-12-24T20:37:32+00:00', db_path: 'data/rsi_cross/rsi_cross.duckdb',
    instruments: 218, active_symbols: 218, total_bars: 249615, cash_symbols: 218, snapshot_rows: 436,
    latest_date: '2026-12-24', source_fno_latest: '2026-12-24', schema_version: 'rsi-cross-1.0',
    mode: 'incremental', nifty: NIFTY,
    suspect_drops: [{ symbol: 'BOSCHLTD', date: '2026-12-23', return_pct: -94.74, prev_close: 55450, close: 2915 }],
    warnings: ['14 symbol(s) have single-day drops'],
    errors: [], last_error: null,
  })
  vi.mocked(rsiApi.fetchRsiCrossDashboard).mockResolvedValue({
    info: {} as rsiApi.RsiCrossStatus,
    daily: { instruments: 218, cross_up: 11, cross_dn: 13, above_ma: 100, below_ma: 118, oversold: 20, overbought: 6, nifty: NIFTY, latest_date: '2026-12-24' },
    weekly: { instruments: 218, cross_up: 2, cross_dn: 42, above_ma: 90, below_ma: 128, oversold: 5, overbought: 0, nifty: NIFTY, latest_date: '2026-12-24' },
    nifty: NIFTY,
    signal_rows: [row()],
    view: 'daily_up',
    view_spec: { label: 'Daily cross-ups', tab: 'Crossed up', timeframe: '1D', signal: 'cross_up', direction: 'asc', order: 'lowest RSI first' },
    view_total: 11,
    tabs: [{ key: 'daily_up', label: 'Crossed up', count: 11 }, { key: 'daily_down', label: 'Crossed down', count: 13 }],
    buckets: { oversold: 20, low: 90, high: 90, overbought: 6 },
    below_pct: 54.1, above_pct: 45.9, weekly_below_pct: 58.7, weekly_above_pct: 41.3, weekly_total_ma: 218,
    saved_cards: [], saved_total: 0, loaded_ist: '25 Dec, 02:07 IST', market_open: false,
  })
  vi.mocked(rsiApi.fetchRsiCrossCashPulse).mockResolvedValue({
    ok: true, refresh_seconds: 20, market_open: false, status_text: 'Market closed', status_class: 'badge-slate',
    quote_time_display: '24 Dec 2026, 16:00:28 IST', quote_time_ist: '16:00:28 IST',
    fetched_time_ist: '02:07:00 IST', latest_date: '2026-12-24', live_symbols: 218, history_symbols: 218,
    cash_cross_up: 6, cash_cross_dn: 25, advancers: 43, decliners: 175, unchanged: 0, warnings: [], stale_quotes: false,
  })
  vi.mocked(rsiApi.fetchRsiCrossScreens).mockResolvedValue([
    { id: 1, user_id: 'dev', name: 'My saved screen', query_string: 'source=futures&timeframe=1W&signal=cross_up', timeframe: '1W', created_at: '2026-12-25T00:00:00Z' },
  ])
}

function renderDashboard() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/rsi-cross']}>
        <RsiCrossDashboardPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  vi.clearAllMocks()
})

describe('RSI Cross helpers', () => {
  it('detects Indian equity market hours in IST', () => {
    // Monday 03:30 UTC = Monday 09:00 IST; 10:15 UTC = 15:45 IST
    expect(isEquityMarketOpen(new Date('2026-12-21T03:30:00Z'))).toBe(true)
    expect(isEquityMarketOpen(new Date('2026-12-21T10:15:00Z'))).toBe(true)
    expect(isEquityMarketOpen(new Date('2026-12-21T03:29:00Z'))).toBe(false)
    expect(isEquityMarketOpen(new Date('2026-12-21T10:16:00Z'))).toBe(false)
    // Saturday 05:00 UTC = 10:30 IST
    expect(isEquityMarketOpen(new Date('2026-12-26T05:00:00Z'))).toBe(false)
  })

  it('formats numbers, percentages, volume and saved-screen summaries', () => {
    expect(fmtNum(null)).toBe('—')
    expect(fmtNum(1234.5)).toBe('1,234.50')
    expect(fmtPct(2.345)).toBe('+2.35%')
    expect(fmtPct(-1.2)).toBe('-1.20%')
    expect(fmtPct(null)).toBe('—')
    expect(fmtVol(12_500_000)).toBe('1.25Cr')
    expect(fmtVol(120_000)).toBe('1.20L')
    expect(fmtVol(4500)).toBe('4.5K')
    expect(savedSummary('', '1D')).toBe('Live cash')
    expect(savedSummary('source=futures&timeframe=1W&signal=cross_up&sector=BANKING&rsi_min=40&rsi_max=70&q=hdfc', '1W'))
      .toBe('Futures EOD · Weekly · Crossed up · BANKING · RSI 40–70 · “hdfc”')
    expect(savedSummary('q=AAA&rsi_max=30')).toBe('Live cash · RSI ≤ 30 · “AAA”')
    expect(savedSummary('source=futures&timeframe=1D&trend=above')).toBe('Futures EOD · RSI above MA')
  })

  it('maps suspect drops per symbol with tooltip text', () => {
    const status = { suspect_drops: [{ symbol: 'BOSCHLTD', date: '2026-12-23', return_pct: -94.74, prev_close: 55450, close: 2915 }] } as Pick<rsiApi.RsiCrossStatus, 'suspect_drops'>
    const map = suspectMap(status as rsiApi.RsiCrossStatus)
    expect(map.get('BOSCHLTD')?.length).toBe(1)
    expect(suspectTitle(map.get('BOSCHLTD'))).toContain('2026-12-23: -94.7%')
    expect(map.get('NOPE')).toBeUndefined()
  })
})

describe('RSI Cross dashboard page', () => {
  it('renders header, warning, ribbon, signal row, live pulse and saved screen', async () => {
    setupMocks()
    renderDashboard()

    expect(await screen.findByText('RSI CROSS')).toBeInTheDocument()
    expect(await screen.findByText(/possible unadjusted splits\/bonus\/demergers/i)).toBeInTheDocument()
    expect(await screen.findByText('Daily cross-ups')).toBeInTheDocument()
    expect(await screen.findByText('ADANIGREEN')).toBeInTheDocument()
    expect(await screen.findByText('Live NSE cash pulse')).toBeInTheDocument()
    expect(await screen.findByText('My saved screen')).toBeInTheDocument()
    expect(screen.getAllByText('Crossed up').length).toBeGreaterThan(0)
    expect(screen.getAllByText(/218 live|live symbols/i).length).toBeGreaterThan(0)
    expect(screen.getByText('NIFTY ABOVE SMA200')).toBeInTheDocument()
    expect(screen.getByText(/1 symbol\(s\)/)).toBeInTheDocument()
  })
})
