import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { PortfolioPage } from '../pages/PortfolioPage'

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

const EMPTY_PORTFOLIO = {
  analytics: {
    total_invested: 0, current_value: 0, unrealized_pnl: 0, unrealized_pnl_pct: 0,
    num_positions: 0, avg_bull_run_score: 0,
    sector_concentration: [], label_distribution: {},
  },
  positions: [],
}

const CONNECTED_BROKER = {
  connected: true, broker: 'dhan', client_id: '1100****', credentials_set_at: '2026-12-25T09:00:00',
  holdings_count: 3, last_synced: '2026-12-25 10:00',
}

const DISCONNECTED_BROKER = {
  connected: false, broker: null, client_id: null, credentials_set_at: null,
  holdings_count: 0, last_synced: null,
}

function renderPortfolio() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <PortfolioPage />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  apiMock.get.mockImplementation((url: string) => {
    if (url === '/portfolio') return Promise.resolve({ data: EMPTY_PORTFOLIO })
    if (url === '/broker/status') return Promise.resolve({ data: CONNECTED_BROKER })
    return Promise.reject(new Error(`unexpected GET ${url}`))
  })
  apiMock.post.mockResolvedValue({
    data: { status: 'DONE', holdings_count: 3, trades_imported: 5 },
  })
})

describe('PortfolioPage broker sync revamp', () => {
  it('shows connected broker status and syncs holdings + trades into the portfolio', async () => {
    renderPortfolio()

    const syncBtn = await screen.findByRole('button', { name: 'Sync Holdings + Trades' })
    expect(document.body.textContent).toContain('DHAN')
    expect(document.body.textContent).toContain('3 synced holdings')
    expect(document.body.textContent).toContain('last synced 2026-12-25 10:00')

    fireEvent.click(syncBtn)

    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith(
        '/broker/sync-trades',
        { from_date: '', to_date: '' },
        { timeout: 0 },
      )
    })
    expect(await screen.findByText('Synced 3 holdings + 5 trades imported.')).toBeInTheDocument()
    // Portfolio query is invalidated after a successful import.
    await waitFor(() => {
      const portfolioCalls = apiMock.get.mock.calls.filter(call => call[0] === '/portfolio')
      expect(portfolioCalls.length).toBeGreaterThanOrEqual(2)
    })
  })

  it('guides the user to connect a broker when none is connected', async () => {
    apiMock.get.mockImplementation((url: string) => {
      if (url === '/portfolio') return Promise.resolve({ data: EMPTY_PORTFOLIO })
      if (url === '/broker/status') return Promise.resolve({ data: DISCONNECTED_BROKER })
      return Promise.reject(new Error(`unexpected GET ${url}`))
    })
    renderPortfolio()

    expect(await screen.findByText(/No broker connected/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Connect broker' })).toHaveAttribute('href', '/settings')
    // Retired Broker page link is gone; broker export CSV upload now lives in Ledger.
    expect(screen.queryByRole('link', { name: /Broker \/ CSV page/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sync Holdings + Trades' })).not.toBeInTheDocument()
  })
})

function makePosition(symbol: string, qty: number, avg: number, ltp: number, overrides: Record<string, unknown> = {}) {
  const invested = qty * avg
  const cv = qty * ltp
  return {
    symbol, qty, avg_cost: avg, invested, ltp, current_value: cv,
    unrealized_pnl: cv - invested, unrealized_pnl_pct: invested ? ((cv - invested) / invested) * 100 : 0,
    sector: 'ENERGY', bull_run_label: 'NEUTRAL', bull_run_score: 41.2, ml_bull_run_score: 38.0, ml_label: 'NEUTRAL',
    ann_score_30d: 10, corp_confidence: 55, rotation_signal: null, key_signal: 'HOLD',
    first_bought: '2026-12-25', last_action_date: '2026-12-25', ...overrides,
  }
}

const MULTI_PORTFOLIO = {
  analytics: {
    total_invested: 5796857.11, current_value: 5436992.81, unrealized_pnl: -359864.3,
    unrealized_pnl_pct: -6.21, num_positions: 4, avg_bull_run_score: 42.5,
    sector_concentration: [{ sector: 'ENERGY', value: 36400, pct: 100 }],
    label_distribution: { NEUTRAL: 2, WATCHLIST: 1 },
  },
  positions: [makePosition('RELIANCE', 14, 2357.14, 2600)],
  brokers: [
    {
      provider: 'dhan', display_name: 'Dhan MCP', active: false, holdings_count: 2, positions_count: 0,
      analytics: {
        total_invested: 32000, current_value: 33500, unrealized_pnl: 1500, unrealized_pnl_pct: 4.69,
        num_positions: 2, avg_bull_run_score: 45, sector_concentration: [], label_distribution: {},
      },
      positions: [makePosition('RELIANCE', 10, 2500, 2600), makePosition('INFY', 5, 1400, 1500)],
      open_positions: [],
    },
    {
      provider: 'hdfc-sky', display_name: 'HDFC Sky MCP', active: true, holdings_count: 2, positions_count: 1,
      analytics: {
        total_invested: 13200, current_value: 13800, unrealized_pnl: 600, unrealized_pnl_pct: 4.55,
        num_positions: 2, avg_bull_run_score: 40, sector_concentration: [], label_distribution: {},
      },
      positions: [makePosition('RELIANCE', 4, 2000, 2600), makePosition('ITC', 2, 400, 420)],
      open_positions: [{
        broker: 'hdfc-sky', symbol: 'RELIANCE', exchange: 'NSE', product: 'MTF',
        segment: 'MTF', qty: 4, avg_cost: 2000, ltp: 2600, pnl: 2400,
      }, {
        broker: 'hdfc-sky', symbol: 'NIFTY26DECFUT', exchange: 'NFO', product: 'NRML',
        segment: 'Derivatives', qty: 50, avg_cost: 24000, ltp: 24100, pnl: 250000,
      }],
    },
  ],
  ledger: {
    provider: 'ledger', display_name: 'Ledger', active: false, holdings_count: 1, positions_count: 0,
    analytics: {
      total_invested: 6500, current_value: 7500, unrealized_pnl: 1000, unrealized_pnl_pct: 15.38,
      num_positions: 1, avg_bull_run_score: 50, sector_concentration: [], label_distribution: {},
    },
    positions: [makePosition('TCS', 2, 3250, 3750)],
    open_positions: [],
  },
}

const MULTI_BROKER_STATUS = {
  connected: true, broker: 'hdfc-sky', client_id: null, holdings_count: 270,
  last_synced: '2026-12-25 21:40:02',
  brokers: [
    { provider: 'dhan', display_name: 'Dhan MCP', connected: true, holdings_count: 184, positions_count: 0, last_synced: '2026-12-25 21:39:57' },
    { provider: 'hdfc-sky', display_name: 'HDFC Sky MCP', connected: true, active: true, holdings_count: 86, positions_count: 1, last_synced: '2026-12-25 21:40:02' },
  ],
}

describe('PortfolioPage multi-broker books', () => {
  beforeEach(() => {
    apiMock.get.mockImplementation((url: string) => {
      if (url === '/portfolio') return Promise.resolve({ data: MULTI_PORTFOLIO })
      if (url === '/broker/status') return Promise.resolve({ data: MULTI_BROKER_STATUS })
      return Promise.reject(new Error(`unexpected GET ${url}`))
    })
  })

  it('opens on a dashboard with one gizmo per connected broker, then separate broker books', async () => {
    renderPortfolio()

    const dhanTab = await screen.findByRole('tab', { name: /Dhan/ })
    const dashboardTab = screen.getByRole('tab', { name: /Dashboard/ })
    const hdfcTab = screen.getByRole('tab', { name: /HDFC Sky/ })
    expect(dashboardTab).toHaveAttribute('aria-selected', 'true')
    expect(dhanTab).toHaveAttribute('aria-selected', 'false')
    expect(hdfcTab).toHaveAttribute('aria-selected', 'false')
    expect(screen.queryByRole('tab', { name: /Ledger/ })).not.toBeInTheDocument()

    // Dashboard renders independent gizmos in connected-broker order with logos.
    expect(screen.getByTestId('broker-gizmo-dhan')).toBeInTheDocument()
    expect(screen.getByTestId('broker-gizmo-hdfc-sky')).toBeInTheDocument()
    expect(document.querySelector('img[src="/broker-logos/dhan.png"]')).toBeTruthy()
    expect(document.querySelector('img[src="/broker-logos/hdfc-sky.png"]')).toBeTruthy()
    const gizmos = screen.getAllByTestId(/^broker-gizmo-/)
    expect(gizmos[0]).toHaveAttribute('data-testid', 'broker-gizmo-dhan')
    expect(gizmos[1]).toHaveAttribute('data-testid', 'broker-gizmo-hdfc-sky')
    expect(screen.getByText('PORTFOLIO DASHBOARD')).toBeInTheDocument()

    // Summary rail combines all books; sync strip lists every connected broker.
    expect(document.body.textContent).toContain('DHAN')
    expect(document.body.textContent).toContain('HDFC SKY')
    expect(document.body.textContent).toContain('270 synced holdings')
    expect(document.body.textContent).toContain('across 2 brokers')
    expect(screen.getByText('₹54.37L')).toBeInTheDocument()

    // Dhan book lists only Dhan holdings (INFY), not HDFC-only ITC or F&O positions.
    fireEvent.click(dhanTab)
    await waitFor(() => expect(dhanTab).toHaveAttribute('aria-selected', 'true'))
    expect(screen.getByRole('link', { name: 'INFY' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'ITC' })).not.toBeInTheDocument()
    expect(screen.queryByText('NIFTY26DECFUT')).not.toBeInTheDocument()

    // HDFC Sky book is separate: MTF holdings join the unified table with a
    // Product column, while only F&O stays in the independent F&O card.
    fireEvent.click(hdfcTab)
    await waitFor(() => expect(hdfcTab).toHaveAttribute('aria-selected', 'true'))
    expect(await screen.findByRole('link', { name: 'ITC' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'INFY' })).not.toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: 'RELIANCE' })).toHaveLength(1)
    expect(screen.getAllByRole('columnheader', { name: /Product/ }).length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('MTF').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('Cash').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('NIFTY26DECFUT')).toBeInTheDocument()
    expect(screen.getByText('F&O POSITIONS — 1')).toBeInTheDocument()

    // Manual ledger is no longer a primary tab; it stays reachable as a fallback from the dashboard.
    fireEvent.click(dashboardTab)
    await waitFor(() => expect(dashboardTab).toHaveAttribute('aria-selected', 'true'))
    fireEvent.click(screen.getByRole('button', { name: 'Open manual ledger' }))
    expect(await screen.findByRole('button', { name: 'Record' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'TCS' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'ITC' })).not.toBeInTheDocument()
  })

  it('renders one tab per Dhan account using its initials and switches books', async () => {
    const DUAL_DHAN = {
      ...MULTI_PORTFOLIO,
      analytics: { ...MULTI_PORTFOLIO.analytics, num_positions: 2, current_value: 51000, unrealized_pnl: 2600 },
      positions: [],
      brokers: [
        {
          provider: 'dhan', account_key: 'dhan', short_code: 'SK', display_name: 'Dhan MCP · SK',
          active: false, holdings_count: 1, positions_count: 0,
          analytics: {
            total_invested: 25000, current_value: 26000, unrealized_pnl: 1000, unrealized_pnl_pct: 4.0,
            num_positions: 1, avg_bull_run_score: 45, sector_concentration: [], label_distribution: {},
          },
          positions: [makePosition('RELIANCE', 10, 2500, 2600)],
          open_positions: [],
        },
        {
          provider: 'dhan', account_key: 'dhan-PD', short_code: 'PD', display_name: 'Dhan MCP · PD',
          active: true, holdings_count: 1, positions_count: 0,
          analytics: {
            total_invested: 22500, current_value: 25000, unrealized_pnl: 2500, unrealized_pnl_pct: 11.11,
            num_positions: 1, avg_bull_run_score: 50, sector_concentration: [], label_distribution: {},
          },
          positions: [makePosition('INFY', 5, 4500, 5000)],
          open_positions: [],
        },
      ],
      ledger: MULTI_PORTFOLIO.ledger,
    }
    apiMock.get.mockImplementation((url: string) => {
      if (url === '/portfolio') return Promise.resolve({ data: DUAL_DHAN })
      if (url === '/broker/status') return Promise.resolve({ data: MULTI_BROKER_STATUS })
      return Promise.reject(new Error(`unexpected GET ${url}`))
    })
    renderPortfolio()

    const skTab = await screen.findByRole('tab', { name: /Dhan.*SK/ })
    const dashboardTab = screen.getByRole('tab', { name: /Dashboard/ })
    const pdTab = screen.getByRole('tab', { name: /Dhan.*PD/ })
    expect(dashboardTab).toHaveAttribute('aria-selected', 'true')
    // Dashboard shows both Dhan accounts in connection order.
    expect(screen.getByTestId('broker-gizmo-dhan')).toBeInTheDocument()
    expect(screen.getByTestId('broker-gizmo-dhan-PD')).toBeInTheDocument()

    fireEvent.click(skTab)
    await waitFor(() => expect(skTab).toHaveAttribute('aria-selected', 'true'))
    expect(screen.getByRole('link', { name: 'RELIANCE' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'INFY' })).not.toBeInTheDocument()

    fireEvent.click(pdTab)
    await waitFor(() => expect(pdTab).toHaveAttribute('aria-selected', 'true'))
    expect(await screen.findByRole('link', { name: 'INFY' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'RELIANCE' })).not.toBeInTheDocument()
    expect(document.body.textContent).toContain('DHAN · PD BOOK')
  })

  it('syncs every connected broker and reports per-broker counts', async () => {
    apiMock.post.mockResolvedValue({
      data: {
        status: 'DONE', broker: 'multi', brokers: ['dhan', 'hdfc-sky'],
        holdings_count: 270, trades_imported: 0,
        providers: [
          { provider: 'dhan', display_name: 'Dhan MCP', status: 'DONE', holdings_count: 184, trades_imported: 0 },
          { provider: 'hdfc-sky', display_name: 'HDFC Sky MCP', status: 'DONE', holdings_count: 86, trades_imported: 0 },
        ],
      },
    })
    renderPortfolio()

    fireEvent.click(await screen.findByRole('button', { name: 'Sync Holdings + Trades' }))

    expect(await screen.findByText(
      'Synced 270 holdings across 2 brokers (Dhan 184 · HDFC Sky 86) + 0 trades imported.',
    )).toBeInTheDocument()
    await waitFor(() => {
      const portfolioCalls = apiMock.get.mock.calls.filter(call => call[0] === '/portfolio')
      expect(portfolioCalls.length).toBeGreaterThanOrEqual(2)
    })
  })
})
