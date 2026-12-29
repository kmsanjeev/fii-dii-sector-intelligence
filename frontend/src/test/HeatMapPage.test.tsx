import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { HeatMapPage } from '../pages/HeatMapPage'

const apiGetMock = vi.hoisted(() => vi.fn())
vi.mock('../api/client', () => ({ api: { get: apiGetMock } }))

const CHECKPOINTS = [
  { id: 'calendar_alignment', status: 'PASS', message: 'aligned' },
  { id: 'contribution_reconciliation', status: 'PASS', message: 'reconciles' },
  { id: 'bulk_block_nse_parity', status: 'PASS', message: '845/845 matched' },
]

const OVERVIEW = {
  schema_version: 'heatmap-1.0', as_of: '2026-12-24', generated_at_utc: '2026-12-26T00:00:00+00:00',
  default_period: '1W',
  periods: [{ code: '1D', sessions: 1, label: 'Daily' }, { code: '1W', sessions: 5, label: 'Weekly' }, { code: '1M', sessions: 20, label: 'Monthly (20 sessions)' }],
  calendar: {
    source: 'official NIFTY 50 cache', window_sessions: 41,
    windows: {
      '1D': { label: 'Daily', sessions: 1, current_window: { start: '2026-12-23', end: '2026-12-24' }, prior_window: { start: '2026-12-22', end: '2026-12-23' } },
      '1W': { label: 'Weekly', sessions: 5, current_window: { start: '2026-12-17', end: '2026-12-24' }, prior_window: { start: '2026-12-10', end: '2026-12-17' } },
      '1M': { label: 'Monthly (20 sessions)', sessions: 20, current_window: { start: '2026-11-26', end: '2026-12-24' }, prior_window: { start: '2026-10-28', end: '2026-11-26' } },
    },
  },
  benchmark: {
    name: 'NIFTY 50', close: 25280.4, source: 'nse_mcp', as_of: '2026-12-24',
    returns: {
      '1D': { current_pct: -0.96, prior_pct: 0.24, delta_pp: -1.2 },
      '1W': { current_pct: -1.48, prior_pct: -0.23, delta_pp: -1.25 },
      '1M': { current_pct: -2.33, prior_pct: 12.0, delta_pp: -14.33 },
    },
  },
  classification: { source: 'company_classification_v5.csv', mapped_symbols: 2171, others_symbols: 617, etf_excluded: 100, others_label: 'Others (unclassified)' },
  checkpoints: CHECKPOINTS,
}

const STOCK_TILES = [
  { symbol: 'AAA', name: 'Alpha Auto', sector: 'AUTO', sector_label: 'Auto', is_unclassified: false, return_pct: 2.5, prior_return_pct: 0.5, delta_pp: 2.0, tv20_cr: 120.5, cmf_cur: 0.2, cmf_prior: 0.1, cmf_delta_pp: 10, flags: [] },
  { symbol: 'BBB', name: 'Beta Tech', sector: 'IT', sector_label: 'It', is_unclassified: false, return_pct: -0.8, prior_return_pct: 0.2, delta_pp: -1.0, tv20_cr: 80.0, cmf_cur: -0.1, cmf_prior: 0.0, cmf_delta_pp: -10, flags: [] },
  { symbol: 'EEE', name: 'Epsilon Other', sector: 'OTHER', sector_label: 'Others (unclassified)', is_unclassified: true, return_pct: null, prior_return_pct: null, delta_pp: null, tv20_cr: 10.0, cmf_cur: null, cmf_prior: null, cmf_delta_pp: null, flags: ['n/a_current', 'n/a_prior'] },
]

const STOCKS = { as_of: '2026-12-24', period: '1W', tiles: STOCK_TILES, universe: 3, liquidity_top_n: 500, top_liquid: ['AAA', 'BBB', 'EEE'] }

const SECTOR_TILES = [
  { sector: 'AUTO', label: 'Auto', is_unclassified: false, return_pct: 1.25, prior_return_pct: -0.4, delta_pp: 1.65, relative_return_pct: 2.7, prior_relative_return_pct: 0.0, turnover_cr: 5000, turnover_share_pct: 10.5, prior_turnover_share_pct: 10.0, turnover_share_delta_pp: 0.5, cmf_cur: 0.1, cmf_prior: 0.0, cmf_delta_pp: 10, constituents: 2, usable_current: 2, usable_prior: 2 },
  { sector: 'OTHER', label: 'Others (unclassified)', is_unclassified: true, return_pct: -0.3, prior_return_pct: 0.1, delta_pp: -0.4, relative_return_pct: 0.0, prior_relative_return_pct: 0.0, turnover_cr: 1000, turnover_share_pct: 2.0, prior_turnover_share_pct: 2.0, turnover_share_delta_pp: 0.0, cmf_cur: -0.05, cmf_prior: 0.0, cmf_delta_pp: -5, constituents: 1, usable_current: 1, usable_prior: 1 },
]
const SECTORS = { as_of: '2026-12-24', period: '1W', tiles: SECTOR_TILES, market_turnover_cr: 50000, market_turnover_prior_cr: 48000 }

const EVIDENCE = {
  as_of: '2026-12-24', period: '1W', sector: 'AUTO', tile: SECTOR_TILES[0],
  metric_definitions: { return: 'contribution to sector return', turnover: 'turnover share delta', cmf: 'price-volume proxy' },
  rows: [
    { symbol: 'AAA', name: 'Alpha Auto', sector: 'AUTO', return_pct: 2.5, prior_return_pct: 0.5, delta_pp: 2.0, return_contribution_pp: 1.3, prior_return_contribution_pp: 0.1, tv20_cr: 120.5, tv_cr: 110, turnover_share_pct: 5.2, turnover_share_delta_pp: 0.4, cmf_cur: 0.2, cmf_prior: 0.1, cmf_delta_pp: 10, cmf_contribution_pp: 8.0, flags: [] },
    { symbol: 'AAZ', name: 'Aaz Auto', sector: 'AUTO', return_pct: -0.05, prior_return_pct: -0.1, delta_pp: 0.05, return_contribution_pp: -0.05, prior_return_contribution_pp: -0.06, tv20_cr: 60, tv_cr: 55, turnover_share_pct: 2.6, turnover_share_delta_pp: 0.1, cmf_cur: 0.05, cmf_prior: 0.0, cmf_delta_pp: 2, cmf_contribution_pp: 2.0, flags: [] },
  ],
}

const NIFTY = {
  as_of: '2026-12-24', period: '1W', universe: 2, constituents_source: 'nifty_50_constituents.csv',
  index: { name: 'NIFTY 50', close: 25280.4, return_pct: -1.48, prior_return_pct: -0.23, delta_pp: -1.25, source: 'nse_mcp', contribution_note: 'Impact proxy = stock return x 20D traded-value weight' },
  tiles: [
    { ...STOCK_TILES[0], weight_proxy_pct: 6.0, impact_contribution_pp: 0.15 },
    { ...STOCK_TILES[1], weight_proxy_pct: 4.0, impact_contribution_pp: -0.03 },
  ],
}

function routeGet(url: string, config?: { params?: Record<string, string> }) {
  if (url === '/heatmap/overview') return Promise.resolve({ data: OVERVIEW })
  if (url === '/heatmap/stocks') return Promise.resolve({ data: STOCKS })
  if (url === '/heatmap/sectors') return Promise.resolve({ data: SECTORS })
  if (url === '/heatmap/nifty50') return Promise.resolve({ data: NIFTY })
  if (url === '/heatmap/sectors/evidence') {
    expect(config?.params?.sector).toBe('AUTO')
    return Promise.resolve({ data: EVIDENCE })
  }
  return Promise.reject(new Error(`unexpected ${url}`))
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter><HeatMapPage /></MemoryRouter></QueryClientProvider>)
}

describe('HeatMapPage', () => {
  beforeEach(() => {
    apiGetMock.mockReset()
    apiGetMock.mockImplementation(routeGet)
  })

  it('renders stocks map with benchmark + checkpoints and opens stock evidence on tile click', async () => {
    renderPage()
    expect(await screen.findByTestId('heatmap-page')).toBeInTheDocument()
    expect(await screen.findByTestId('heat-stock-AAA')).toBeInTheDocument()
    // Side-by-side: current and prior maps are both rendered with identical symbols.
    expect(screen.getByTestId('heat-prior-stock-AAA')).toBeInTheDocument()
    expect(screen.getByTestId('heatmap-side-current').textContent).toContain('CURRENT')
    expect(screen.getByTestId('heatmap-side-prior').textContent).toContain('PRIOR')
    expect(screen.getByTestId('nifty-benchmark').textContent).toContain('-1.48%')
    expect(screen.getByTestId('checkpoint-summary').textContent).toContain('Pass: 3/3')
    expect(screen.getByText(/Current 2026-12-17 → 2026-12-24/)).toBeInTheDocument()

    fireEvent.click(screen.getByTestId('heat-stock-AAA'))
    expect(await screen.findByTestId('heat-drawer')).toBeInTheDocument()
    expect(screen.getByTestId('heat-drawer').textContent).toContain('Alpha Auto')
    expect(screen.getByTestId('heat-drawer').textContent).toContain('+2.50%')

    fireEvent.click(screen.getByTestId('universe-all'))
    expect(screen.getByTestId('universe-all')).toBeInTheDocument()
  })

  it('sector tile opens contributing-stock evidence sorted by active metric and stock row drills down', async () => {
    renderPage()
    await screen.findByTestId('heatmap-page')
    fireEvent.click(screen.getByTestId('tab-sectors'))
    expect(await screen.findByTestId('heat-sector-AUTO')).toBeInTheDocument()
    expect(screen.getByTestId('heat-prior-sector-AUTO')).toBeInTheDocument()

    fireEvent.click(screen.getByTestId('heat-sector-AUTO'))
    await waitFor(() => expect(apiGetMock).toHaveBeenCalledWith('/heatmap/sectors/evidence', { params: { sector: 'AUTO', period: '1W' } }))
    expect(await screen.findByTestId('heat-drawer')).toBeInTheDocument()
    expect(screen.getByTestId('evidence-row-AAA')).toBeInTheDocument()
    expect(screen.getByTestId('heat-drawer').textContent).toContain('+1.30pp')

    fireEvent.click(screen.getByTestId('sector-metric-turnover'))
    expect(screen.getByTestId('heat-drawer').textContent).toContain('Turnover-share Δ')

    fireEvent.click(screen.getByTestId('evidence-row-AAA'))
    expect(await screen.findByTestId('heat-drawer')).toBeInTheDocument()
    expect(screen.getByTestId('heat-drawer').textContent).toContain('Alpha Auto')
    expect(screen.getByTestId('heat-drawer').textContent).toContain('Open stock page')
  })

  it('NIFTY 50 tab shows index header and contributor drawer on header click', async () => {
    renderPage()
    await screen.findByTestId('heatmap-page')
    fireEvent.click(screen.getByTestId('tab-nifty50'))
    expect(await screen.findByTestId('heat-nifty-AAA')).toBeInTheDocument()
    fireEvent.click(screen.getAllByTestId('heat-group-nifty50')[0])
    expect(await screen.findByTestId('heat-drawer')).toBeInTheDocument()
    expect(screen.getByTestId('nifty-row-AAA')).toBeInTheDocument()
    expect(screen.getByTestId('heat-drawer').textContent).toContain('NIFTY 50 contributors')
  })
})
