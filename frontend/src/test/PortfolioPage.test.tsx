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
    expect(screen.getByRole('link', { name: 'Broker / CSV page' })).toHaveAttribute('href', '/broker')
    expect(screen.queryByRole('button', { name: 'Sync Holdings + Trades' })).not.toBeInTheDocument()
  })
})
