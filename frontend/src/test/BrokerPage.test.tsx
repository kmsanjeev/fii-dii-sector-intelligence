import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { BrokerPage } from '../pages/BrokerPage'

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  delete: vi.fn(),
}))
const getApiErrorDetailMock = vi.hoisted(
  () => vi.fn((_err: unknown, fallback: string) => fallback),
)

vi.mock('../api/client', () => ({
  api: apiMock,
  getApiErrorDetail: getApiErrorDetailMock,
}))

const STATUS = {
  connected: true,
  broker: 'hdfc-sky',
  client_id: null,
  holdings_count: 240,
  positions_count: 1,
  last_synced: '2026-12-25 21:40:02',
  connection_mode: 'mcp',
  brokers: [
    { provider: 'dhan', display_name: 'Dhan MCP', connected: true, active: false, holdings_count: 184, positions_count: 0, last_synced: '2026-12-25 21:39:57' },
    { provider: 'hdfc-sky', display_name: 'HDFC Sky MCP', connected: true, active: true, holdings_count: 56, positions_count: 1, last_synced: '2026-12-25 21:40:02' },
    { provider: 'zerodha-kite', display_name: 'Zerodha Kite MCP', connected: false, holdings_count: 0, positions_count: 0, last_synced: null },
  ],
}

const DHAN_HOLDINGS = {
  broker: 'dhan', total: 1, last_synced: '2026-12-25 21:39:57',
  holdings: [{
    symbol: 'INFY', exchange: 'NSE', isin: 'INE009A01021', qty: 45, avg_cost: 1354.51, ltp: 1083.5,
    current_value: 48757.5, pnl: -12195.45, pnl_pct: -20.01, last_synced: '2026-12-25 21:39:57',
    label: 'WATCHLIST', bull_run_score: 38, sector: 'IT', ml_bull_run_score: 41, rotation_signal: null,
    key_signal: 'WATCHLIST', broker: 'dhan',
  }],
}

const HDFC_HOLDINGS = {
  broker: 'hdfc-sky', total: 2, last_synced: '2026-12-25 21:40:02',
  holdings: [
    {
      symbol: 'ACC', exchange: 'NSE', isin: 'INE012A01025', qty: 28, avg_cost: 1832.02, ltp: 1048.8,
      current_value: 29366.4, pnl: -21930.16, pnl_pct: -42.74, last_synced: '2026-12-25 21:40:02',
      label: 'NEUTRAL', bull_run_score: 44, sector: 'CEMENT', ml_bull_run_score: 40, rotation_signal: null,
      key_signal: 'CONSIDER STOP LOSS', broker: 'hdfc-sky',
    },
    {
      symbol: 'ITC', exchange: 'NSE', isin: 'INE154A01025', qty: 214, avg_cost: 376.95, ltp: 296.5,
      current_value: 63451.0, pnl: -17216.3, pnl_pct: -21.34, last_synced: '2026-12-25 21:40:02',
      label: 'NEUTRAL', bull_run_score: 41, sector: 'FMCG', ml_bull_run_score: 39, rotation_signal: null,
      key_signal: 'CONSIDER STOP LOSS', broker: 'hdfc-sky',
    },
  ],
}

const HDFC_POSITIONS = {
  broker: 'hdfc-sky', total: 1,
  positions: [{
    broker: 'hdfc-sky', symbol: 'NIFTY26DECFUT', exchange: 'NFO', product: 'NRML',
    segment: 'Derivatives', qty: 50, avg_cost: 24000, ltp: 24100, pnl: 250000,
    last_synced: '2026-12-25 21:40:02',
  }],
}

function mockApi() {
  apiMock.get.mockImplementation((url: string, config?: { params?: { broker?: string } }) => {
    if (url === '/broker/status') return Promise.resolve({ data: STATUS })
    if (url === '/broker/holdings') {
      const broker = config?.params?.broker
      if (broker === 'hdfc-sky') return Promise.resolve({ data: HDFC_HOLDINGS })
      if (broker === 'dhan') return Promise.resolve({ data: DHAN_HOLDINGS })
      return Promise.resolve({ data: { broker: 'all', total: 0, last_synced: null, holdings: [], message: 'No holdings synced yet.' } })
    }
    if (url === '/broker/positions') {
      const broker = config?.params?.broker
      if (broker === 'hdfc-sky') return Promise.resolve({ data: HDFC_POSITIONS })
      return Promise.resolve({ data: { broker, total: 0, positions: [], message: 'No open positions synced.' } })
    }
    return Promise.reject(new Error(`unexpected GET ${url}`))
  })
  apiMock.post.mockResolvedValue({ data: { status: 'DONE' } })
}

function renderBroker() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <BrokerPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  mockApi()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('BrokerPage multi-broker redesign', () => {
  it('shows connected brokers in a compact strip and separate book tabs', async () => {
    renderBroker()

    expect(await screen.findByRole('tab', { name: /Dhan/ })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tab', { name: /HDFC Sky/ })).toHaveAttribute('aria-selected', 'false')
    expect(document.body.textContent).toContain('240 total')
    expect(document.body.textContent).toContain('last sync 2026-12-25 21:40:02')
    expect(document.body.textContent).toContain('+1 open pos')
    expect(screen.queryByRole('tab', { name: /Zerodha Kite/ })).not.toBeInTheDocument()

    // Dhan book shows only Dhan holdings and no open positions.
    expect(await screen.findByRole('link', { name: 'INFY' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'ITC' })).not.toBeInTheDocument()
    expect(screen.queryByText('NIFTY26DECFUT')).not.toBeInTheDocument()

    // HDFC Sky book: own holdings, pledged/MTF note, and F&O positions table.
    fireEvent.click(screen.getByRole('tab', { name: /HDFC Sky/ }))
    expect(await screen.findByRole('link', { name: 'ITC' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'ACC' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'INFY' })).not.toBeInTheDocument()
    expect(screen.getByText('OPEN POSITIONS (F&O / MTF) — 1')).toBeInTheDocument()
    expect(screen.getByText('NIFTY26DECFUT')).toBeInTheDocument()
    expect(document.body.textContent).toContain('includes pledged / MTF shares')
    await waitFor(() => {
      expect(apiMock.get).toHaveBeenCalledWith('/broker/holdings', { params: { broker: 'hdfc-sky' } })
      expect(apiMock.get).toHaveBeenCalledWith('/broker/positions', { params: { broker: 'hdfc-sky' } })
    })
  })

  it('syncs all connected brokers from one compact toolbar and reports per-broker counts', async () => {
    apiMock.post.mockResolvedValue({
      data: {
        status: 'DONE', broker: 'multi', brokers: ['dhan', 'hdfc-sky'], holdings_count: 240,
        positions_count: 1, trades_imported: 0,
        providers: [
          { provider: 'dhan', display_name: 'Dhan MCP', status: 'DONE', holdings_count: 184, positions_count: 0, trades_imported: 0 },
          { provider: 'hdfc-sky', display_name: 'HDFC Sky MCP', status: 'DONE', holdings_count: 56, positions_count: 1, trades_imported: 0 },
        ],
      },
    })
    renderBroker()

    const syncBtn = await screen.findByRole('button', { name: 'Sync All Brokers' })
    fireEvent.click(syncBtn)

    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/sync', undefined, { timeout: 0 })
    })
    expect(await screen.findByText(
      'Synced 240 holdings across 2 brokers (Dhan 184 · HDFC Sky 56) · 1 open position',
    )).toBeInTheDocument()
  })

  it('keeps CSV import collapsed into a toggleable one-line panel', async () => {
    renderBroker()
    await screen.findByRole('tab', { name: /Dhan/ })
    expect(screen.queryByLabelText('Holdings CSV')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /CSV/ }))
    expect(screen.getByLabelText('Holdings CSV')).toBeInTheDocument()
    expect(screen.getByLabelText('Trades CSV')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Import CSV' })).toBeInTheDocument()
  })
})
