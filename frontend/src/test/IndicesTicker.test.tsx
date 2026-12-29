import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { IndicesTicker } from '../components/platform/IndicesTicker'
import { fetchIndicesTicker, type IndexTick, type IndicesTickerResponse } from '../api/client'
import { isEquityMarketOpen, isNseLiveSessionOpen } from '../utils/marketHours'

vi.mock('../api/client', () => ({
  fetchIndicesTicker: vi.fn(),
}))

const fetchMock = vi.mocked(fetchIndicesTicker)

function baseItem(overrides: Partial<IndexTick> = {}): IndexTick {
  return {
    name: 'NIFTY 50',
    ret_30d: 1.5,
    ret_365d: 5.2,
    momentum_score: 3.4,
    ...overrides,
  }
}

function livePayload(overrides: Partial<IndicesTickerResponse> = {}): IndicesTickerResponse {
  return {
    indices: [
      baseItem({
        live_price: 25290,
        live_change: -100.65,
        live_change_pct: -0.4,
        live_prev_close: 25390.65,
        live_timestamp: '29-Dec-2026 11:24',
        live_source: 'nse_all_indices',
      }),
    ],
    count: 1,
    mode: 'live',
    market_open: true,
    source: 'nse_all_indices',
    as_of: '29-Dec-2026 11:24',
    fetched_at_ist: '29 Dec 2026, 11:24:05 IST',
    stale: false,
    fallback: false,
    refresh_seconds: 1,
    warnings: [],
    ...overrides,
  }
}

function renderTicker() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <IndicesTicker />
    </QueryClientProvider>,
  )
}

afterEach(() => {
  vi.clearAllMocks()
})

describe('IndicesTicker', () => {
  it('renders live index level and intraday change during market hours', async () => {
    fetchMock.mockResolvedValue(livePayload())
    renderTicker()

    expect((await screen.findAllByText('25,290.00')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('-0.40%').length).toBeGreaterThan(0)
    // LIVE appears only in the NSE header badge, not against every symbol.
    expect(screen.getAllByText('LIVE')).toHaveLength(1)
    expect(screen.queryByText('30D')).not.toBeInTheDocument()
    expect(screen.getByTitle(/Live NSE index quotes/)).toBeInTheDocument()
  })

  it('keeps the 30D snapshot marquee outside market hours / when backend falls back', async () => {
    fetchMock.mockResolvedValue({
      indices: [baseItem()],
      count: 1,
      mode: 'static',
      market_open: false,
      source: 'index_momentum',
      as_of: null,
      stale: false,
      fallback: false,
      refresh_seconds: 1,
      warnings: [],
    })
    renderTicker()

    expect((await screen.findAllByText('+1.50%')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('30D')).toHaveLength(1)
    expect(screen.queryByText('25,290.00')).not.toBeInTheDocument()
    expect(screen.getByTitle(/NSE index 30D returns/)).toBeInTheDocument()
  })

  it('marks stale live quotes and falls back per item when a live quote is missing', async () => {
    fetchMock.mockResolvedValue({
      ...livePayload({ stale: true, warnings: ['Showing last fetched live index quotes (2 min old).'] }),
      indices: [
        baseItem({
          name: 'NIFTY 50',
          live_price: 25290,
          live_change: -100.65,
          live_change_pct: -0.4,
        }),
        baseItem({ name: 'NIFTY IT', ret_30d: -2.25 }),
      ],
      count: 2,
    })
    renderTicker()

    expect((await screen.findAllByText('STALE')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('STALE')).toHaveLength(1)
    expect(screen.getAllByText('25,290.00').length).toBeGreaterThan(0)
    expect(screen.getAllByText('-2.25%').length).toBeGreaterThan(0)
    expect(screen.getByTitle(/Showing last fetched live index quotes/)).toBeInTheDocument()
  })

  it('classifies IST equity hours and live NSE session boundaries', () => {
    // Tuesday 29 Dec 2026
    expect(isEquityMarketOpen(new Date('2026-12-29T03:30:00Z'))).toBe(true) // 09:00 IST
    expect(isNseLiveSessionOpen(new Date('2026-12-29T03:44:00Z'))).toBe(false) // 09:14 IST
    expect(isNseLiveSessionOpen(new Date('2026-12-29T03:45:00Z'))).toBe(true) // 09:15 IST
    expect(isNseLiveSessionOpen(new Date('2026-12-29T10:00:00Z'))).toBe(true) // 15:30 IST
    expect(isNseLiveSessionOpen(new Date('2026-12-29T10:01:00Z'))).toBe(false) // 15:31 IST
    expect(isNseLiveSessionOpen(new Date('2026-12-26T05:00:00Z'))).toBe(false) // Saturday
  })
})
