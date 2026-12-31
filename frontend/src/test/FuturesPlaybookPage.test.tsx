import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { FuturesPlaybookPage } from '../pages/FuturesPlaybookPage'
import {
  cancelPlaybookPaperTrade,
  closePlaybookPaperTrade,
  createPlaybookPaperTrade,
  fetchFuturesPlaybook,
  fetchPlaybookPaper,
  fetchPlaybookQuotes,
  fetchReplayJob,
  fetchReplayStatus,
  markPlaybookPaper,
  snapshotPaperJournal,
  startPlaybookReplay,
  type FuturesPlaybookResponse,
  type PaperBookResponse,
  type PlaybookPaperTrade,
  type PlaybookPlan,
  type PlaybookReplayResponse,
  type ReplayStatusResponse,
} from '../api/client'

vi.mock('../api/client', () => ({
  fetchFuturesPlaybook: vi.fn(),
  fetchPlaybookPaper: vi.fn(),
  fetchPlaybookQuotes: vi.fn(),
  fetchReplayStatus: vi.fn(),
  fetchReplayJob: vi.fn(),
  createPlaybookPaperTrade: vi.fn(),
  markPlaybookPaper: vi.fn(),
  closePlaybookPaperTrade: vi.fn(),
  cancelPlaybookPaperTrade: vi.fn(),
  startPlaybookReplay: vi.fn(),
  snapshotPaperJournal: vi.fn(),
}))

const fetchMock = vi.mocked(fetchFuturesPlaybook)
const paperMock = vi.mocked(fetchPlaybookPaper)
const quotesMock = vi.mocked(fetchPlaybookQuotes)
const replayStatusMock = vi.mocked(fetchReplayStatus)
const startReplayMock = vi.mocked(startPlaybookReplay)
const fetchReplayJobMock = vi.mocked(fetchReplayJob)
const snapshotJournalMock = vi.mocked(snapshotPaperJournal)
const createPaperMock = vi.mocked(createPlaybookPaperTrade)
const markPaperMock = vi.mocked(markPlaybookPaper)
const closePaperMock = vi.mocked(closePlaybookPaperTrade)
const cancelPaperMock = vi.mocked(cancelPlaybookPaperTrade)

function emptyBook(): PaperBookResponse {
  return {
    contract_version: 'futures-playbook-paper-1.0',
    updated_at: '29 Dec 2026, 14:30:00 IST',
    trades: [], open_trades: [], closed_trades: [],
    summary: {
      open_count: 0, armed_count: 0, active_count: 0, closed_count: 0,
      unrealized_pnl_inr: 0, realized_pnl_inr: 0, total_pnl_inr: 0,
      open_planned_risk_inr: 0, closed_expectancy_r: null, closed_win_rate_pct: null, closed_total_r: 0,
    },
  }
}

function makePaperTrade(overrides: Partial<PlaybookPaperTrade> = {}): PlaybookPaperTrade {
  return {
    id: 'PT-1', created_at: '29 Dec 2026, 14:25:00 IST', symbol: 'LONGSTRONG', sector: 'PHARMA',
    direction: 'LONG', setup: 'SECTOR ROTATION MOMENTUM', status: 'OPEN',
    entry_trigger: 1002, entry_price: 1002, stop_loss: 995, target1: 1012.5, target2: 1019.5,
    lot_size: 100, lots: 7, qty: 700, risk_budget_inr: 5000, planned_risk_inr: 4900,
    planned_reward_t1_inr: 7350, planned_reward_t2_inr: 12250,
    last_price: 1005, last_price_source: 'yahoo_live', last_checked_at: '29 Dec 2026, 14:30:00 IST',
    mtm_pnl: 2100, mtm_r: 0.43, t1_hit: false, mfe_r: 0.43, mae_r: 0,
    exit_price: null, exit_reason: null, closed_at: null, realized_pnl: null, realized_r: null,
    updates: [], is_open: true,
    ...overrides,
  }
}

function bookWithTrades(overrides: Partial<PaperBookResponse> = {}): PaperBookResponse {
  const armed = makePaperTrade({
    id: 'PT-ARMED', symbol: 'SHORTWEAK', direction: 'SHORT', status: 'ARMED',
    entry_trigger: 498, entry_price: null, stop_loss: 505, target1: 487.5, target2: 480.5,
    lot_size: 200, lots: 3, qty: 600, last_price: 500, mtm_pnl: 0, mtm_r: 0, is_open: true,
  })
  const open = makePaperTrade()
  const closed = makePaperTrade({
    id: 'PT-CLOSED', symbol: 'LONGSTRONG', status: 'T2_HIT', is_open: false,
    entry_price: 1002, exit_price: 1019.5, realized_pnl: 12250, realized_r: 2.5,
    gross_pnl: 12600, costs_inr: 350,
    closed_at: '29 Dec 2026, 14:28:00 IST', mtm_pnl: 12250, mtm_r: 2.5,
  })
  return {
    ...emptyBook(),
    trades: [open, armed, closed],
    open_trades: [open, armed],
    closed_trades: [closed],
    summary: {
      open_count: 2, armed_count: 1, active_count: 1, closed_count: 1,
      unrealized_pnl_inr: 2100, realized_pnl_inr: 12250, total_pnl_inr: 14350, total_costs_inr: 275,
      open_planned_risk_inr: 9100, closed_expectancy_r: 2.5, closed_win_rate_pct: 100, closed_total_r: 2.5,
    },
    guards: {
      trades_today: 2, max_trades_per_day: 5, open_trades: 2, max_open_trades: 5,
      open_planned_risk_inr: 9100, max_open_risk_inr: 25000, today_realized_pnl_inr: 12250,
      max_daily_loss_inr: 10000, kill_switch_active: false, entry_cutoff_ist: '13:00',
    },
    ...overrides,
  }
}

function makePlan(direction: 'LONG' | 'SHORT', symbol: string): PlaybookPlan {
  const long = direction === 'LONG'
  return {
    symbol,
    sector: long ? 'PHARMA' : 'METAL',
    direction,
    setup: long ? 'SECTOR ROTATION MOMENTUM' : 'TREND + OI CONFIRMATION',
    confidence: {
      screening_score: long ? 82 : 76,
      grade: 'A_WATCH',
      status: 'UNCALIBRATED',
      note: 'EOD screening heuristic only. Not a win probability; backtest + paper trading required.',
    },
    entry: { trigger: long ? 1002 : 498, zone_low: long ? 999.5 : 496.5, zone_high: long ? 1003.5 : 500.5 },
    stop_loss: long ? 995 : 505,
    stop_distance_pct: 0.7,
    targets: { t1: long ? 1012.5 : 487.5, t2: long ? 1019.5 : 480.5, target_r1: 1.5, target_r2: 2.5 },
    reward_risk: { t1: 1.5, t2: 2.5 },
    sizing: {
      lot_size: long ? 100 : 200,
      lots: long ? 7 : 3,
      qty: long ? 700 : 600,
      risk_budget_inr: 5000,
      one_lot_risk_inr: long ? 700 : 1400,
      max_loss_inr: long ? 4900 : 4200,
      reward_t1_inr: 7350,
      reward_t2_inr: 12250,
      tradable: true,
      note: 'Risk-based sizing; margin not included — verify with broker.',
    },
    rationale: [long ? 'Daily trend STRONG_UPTREND' : 'Daily trend DOWNTREND'],
    invalidation: ['Invalid on a 5m/15m close beyond stop.', 'No fresh entry after 13:00 IST.'],
    data: {
      close: long ? 1000 : 500,
      atr_14: 10,
      atr_pct: 1.0,
      trend: long ? 'STRONG_UPTREND' : 'DOWNTREND',
      rsi: long ? 60 : 40,
      ret_30d: long ? 8 : -8,
      fno_oi_signal: long ? 'LONG_BUILDUP' : 'SHORT_BUILDUP',
      sector_rotation: long ? 'EARLY_ROTATION' : 'DISTRIBUTION',
      as_of_technical: '2026-12-28',
      as_of_fno: '2026-12-24',
    },
    paper_only: true,
  }
}

function makePlaybook(overrides: Partial<FuturesPlaybookResponse> = {}): FuturesPlaybookResponse {
  return {
    contract_version: 'futures-playbook-1.0',
    as_of: {
      technical: '2026-12-28', fno: '2026-12-24', rotation: '2026-12-28',
      participant: '2026-12-28', generated_at: '29 Dec 2026, 14:12 IST',
    },
    market_context: {
      regime: 'NEUTRAL', smart_money_score: 1.19,
      rotation_counts: { NEUTRAL: 21, EARLY_ROTATION: 4 }, stance: 'CAUTIOUS',
    },
    inputs: {
      capital: 1000000, risk_per_trade_pct: 0.5, risk_budget_inr: 5000,
      per_side: 3, min_score: 50,
    },
    universe_scanned: 224,
    universe_eligible: 218,
    scored_long: 91,
    scored_short: 159,
    longs: [makePlan('LONG', 'LONGSTRONG')],
    shorts: [makePlan('SHORT', 'SHORTWEAK')],
    no_trade: false,
    no_trade_reason: null,
    validation: {
      status: 'UNCALIBRATED', paper_only: true,
      note: 'Phase 1 EOD screening heuristics. No intraday futures backtest/forward calibration yet.',
    },
    warnings: [
      'Scores are UNCALIBRATED EOD screening heuristics, not win probabilities; paper-trade/backtest first.',
      'Intraday confirmation (5m/15m VWAP + relative volume) is required before entry.',
      'F&O snapshot 2026-12-24 is 4 day(s) older than price data 2026-12-28; OI contribution is down-weighted 50%.',
    ],
    ...overrides,
  }
}

function emptyReplayStatus(): ReplayStatusResponse {
  return {
    contract_version: 'futures-playbook-replay-status-1.0',
    coverage: [],
    available_bars: 0,
    last_replay: null,
    updated_at: '29 Dec 2026, 16:00:00 IST',
  }
}

function makeReplayResponse(): PlaybookReplayResponse {
  return {
    contract_version: 'futures-playbook-replay-1.0',
    generated_at: '29 Dec 2026, 16:05:00 IST',
    interval: '5m',
    available: true,
    qty_mode: 'actual_fno_contract_lot_size_1_lot',
    lot_sizes_used: { AAA: 150 },
    bars: {
      rows: 18, symbols: ['AAA', 'BBB'], sessions: 1,
      start: '2026-12-28', end: '2026-12-28', sources: ['unit_test'],
    },
    paper_trades: [{
      id: 'RP-20261228-AAA-LONG', created_at: '2026-12-28 09:30:00', symbol: 'AAA',
      direction: 'LONG', status: 'T2_HIT', exit_reason: 'TARGET',
      entry_price: 101.2, exit_price: 105.0, stop_loss: 99.0, target1: 104.5, target2: 106.0,
      qty: 100, planned_risk_inr: 220, gross_pnl: 380, costs_inr: 30, realized_pnl: 350,
      realized_r: 1.59, replay: true,
    }],
    paper_summary: {
      total_trades: 1, wins: 1, losses: 0, win_rate_pct: 100, total_r: 1.59,
      expectancy_r: 1.59, profit_factor: null, net_pnl_inr: 350, max_drawdown_r: 0,
      long_trades: 1, short_trades: 0,
    },
    validation: { status: 'REPLAY_ONLY', paper_only: true, note: 'Replay uses stored bars.' },
    warnings: ['Replay/backtest is UNCALIBRATED.'],
  }
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <FuturesPlaybookPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  paperMock.mockResolvedValue(emptyBook())
  replayStatusMock.mockResolvedValue(emptyReplayStatus())
  startReplayMock.mockResolvedValue({ job_id: 'job-1', status: 'running' })
  fetchReplayJobMock.mockResolvedValue({ job_id: 'job-1', status: 'done', result: makeReplayResponse() })
  snapshotJournalMock.mockResolvedValue({
    date: '2026-12-29', trade_count: 1, generated_at: '29 Dec 2026, 15:40:00 IST',
  })
  quotesMock.mockResolvedValue({
    market_open: true,
    status: 'live',
    quotes: {
      LONGSTRONG: {
        price: 1015.5, source: 'nse_mcp', eod_close: 1000, change_pct: 1.55,
        live: true, market_open: true, quote_date: '2026-12-29', quote_time: '15:00:00', stale: false,
      },
      SHORTWEAK: {
        price: 497.5, source: 'nse_mcp', eod_close: 500, change_pct: -0.5,
        live: true, market_open: true, quote_date: '2026-12-29', quote_time: '15:00:00', stale: false,
      },
    },
    fetched_at: '29 Dec 2026, 15:00:00 IST',
    warnings: [],
  })
  createPaperMock.mockResolvedValue(makePaperTrade({ status: 'ARMED', entry_price: null }))
  markPaperMock.mockResolvedValue(bookWithTrades())
  closePaperMock.mockResolvedValue(bookWithTrades())
  cancelPaperMock.mockResolvedValue(emptyBook())
})

afterEach(() => {
  vi.clearAllMocks()
})

describe('FuturesPlaybookPage', () => {
  it('renders long and short plans with explicit risk, invalidation and uncalibrated boundary', async () => {
    fetchMock.mockResolvedValue(makePlaybook())
    renderPage()

    expect((await screen.findAllByText('LONGSTRONG')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('SHORTWEAK').length).toBeGreaterThan(0)
    expect(screen.getByTestId('futures-playbook-page').textContent).toContain('UNCALIBRATED · PAPER ONLY')
    expect(screen.getByTestId('playbook-warnings').textContent).toContain('F&O snapshot 2026-12-24 is 4 day(s) older')
    const longCard = screen.getByTestId('playbook-plan-LONGSTRONG')
    expect(longCard.textContent).toContain('1,002.00')
    expect(longCard.textContent).toContain('995.00')
    expect(longCard.textContent).toContain('1,012.50')
    expect(longCard.textContent).toContain('100 / 700')
    expect(longCard.textContent).toContain('₹5,000')
    expect(longCard.textContent).toContain('LONG')
    const shortCard = screen.getByTestId('playbook-plan-SHORTWEAK')
    expect(shortCard.textContent).toContain('SHORT')
    expect(shortCard.textContent).toContain('498.00')
    expect(shortCard.textContent).toContain('0.7')
    expect(shortCard.textContent).toContain('0.7')
    expect(fetchMock).toHaveBeenCalledWith({ capital: 1000000, risk_pct: 0.5, per_side: 3 })
  })

  it('shows the live NSE MCP price with only a green glowing live dot', async () => {
    fetchMock.mockResolvedValue(makePlaybook())
    renderPage()
    await screen.findAllByText('LONGSTRONG')

    await waitFor(() => expect(quotesMock).toHaveBeenCalledWith(['LONGSTRONG', 'SHORTWEAK']))
    const longCard = screen.getByTestId('playbook-plan-LONGSTRONG')
    await waitFor(() => expect(longCard.textContent).toContain('1,015.50'))
    expect(longCard.textContent).toContain('Live price')
    const dot = screen.getByTestId('live-dot-LONGSTRONG')
    expect(dot.className).toContain('live-dot--live')
    expect(dot.getAttribute('data-live-state')).toBe('live')
    expect(dot.getAttribute('aria-label')).toBe('Live market quote (NSE MCP)')
    // The old verbose subtitle/source line must be gone.
    expect(longCard.textContent).not.toContain('Yahoo')
    expect(longCard.textContent).not.toContain('vs EOD')
    expect(longCard.textContent).not.toContain('from trigger')
    expect(longCard.textContent).not.toContain('trigger reached')
    expect(longCard.textContent).not.toContain('EOD fallback')

    const shortCard = screen.getByTestId('playbook-plan-SHORTWEAK')
    await waitFor(() => expect(shortCard.textContent).toContain('497.50'))
    expect(screen.getByTestId('live-dot-SHORTWEAK').className).toContain('live-dot--live')
  })

  it('shows a red dot when the market is closed and hides quote source text', async () => {
    fetchMock.mockResolvedValue(makePlaybook())
    quotesMock.mockResolvedValue({
      market_open: false,
      status: 'closed',
      quotes: {
        LONGSTRONG: {
          price: 995, source: 'nse_mcp', eod_close: 995, change_pct: 0,
          live: false, market_open: false, quote_date: '2026-12-29', quote_time: '15:30:00', stale: true,
        },
        SHORTWEAK: {
          price: 505, source: 'eod_close', eod_close: 505, change_pct: 0,
          live: false, market_open: false, quote_date: null, quote_time: null, stale: true,
        },
      },
      fetched_at: '29 Dec 2026, 16:00:00 IST',
      warnings: [],
    })
    renderPage()
    await screen.findAllByText('LONGSTRONG')

    const longCard = screen.getByTestId('playbook-plan-LONGSTRONG')
    await waitFor(() => expect(longCard.textContent).toContain('995.00'))
    const dot = screen.getByTestId('live-dot-LONGSTRONG')
    expect(dot.className).toContain('live-dot--closed')
    expect(dot.getAttribute('data-live-state')).toBe('closed')
    expect(dot.getAttribute('aria-label')).toBe('Market closed')
    expect(longCard.textContent).not.toContain('EOD fallback')
    expect(longCard.textContent).not.toContain('Market closed')
    expect(screen.getByTestId('live-dot-SHORTWEAK').className).toContain('live-dot--closed')
  })

  it('shows a clear NO TRADE state when no setup passes filters', async () => {
    fetchMock.mockResolvedValue(makePlaybook({
      longs: [], shorts: [], no_trade: true,
      no_trade_reason: 'No stock futures passed the current score/liquidity/ATR filters.',
    }))
    renderPage()

    expect((await screen.findByTestId('playbook-no-trade')).textContent).toContain('NO TRADE')
    expect(screen.getByTestId('playbook-no-trade').textContent).toContain('No stock futures passed')
  })

  it('arms a paper trade from a plan and shows the paper book', async () => {
    fetchMock.mockResolvedValue(makePlaybook())
    paperMock.mockResolvedValueOnce(emptyBook()).mockResolvedValue(bookWithTrades())
    renderPage()
    await screen.findAllByText('LONGSTRONG')

    fireEvent.click(screen.getByTestId('paper-trade-LONGSTRONG'))
    await waitFor(() => expect(createPaperMock).toHaveBeenCalledWith({
      symbol: 'LONGSTRONG', direction: 'LONG', capital: 1000000, risk_pct: 0.5, per_side: 3,
    }))
    expect(await screen.findByTestId('paper-message')).toHaveTextContent('Paper trade armed')
    const book = await screen.findByTestId('paper-book')
    expect(book.textContent).toContain('PT-1')
    expect(book.textContent).toContain('SHORTWEAK')
    expect(book.textContent).toContain('T2_HIT')
  })

  it('shows paper positions with MTM and supports mark/close/cancel actions', async () => {
    fetchMock.mockResolvedValue(makePlaybook())
    paperMock.mockResolvedValue(bookWithTrades())
    markPaperMock.mockResolvedValue(bookWithTrades({
      updated_at: '29 Dec 2026, 14:35:00 IST',
      warnings: ['SHORTWEAK: live quote unavailable (Timeout).'],
    }))
    renderPage()
    await screen.findAllByText('LONGSTRONG')

    const book = await screen.findByTestId('paper-book')
    expect(book.textContent).toContain('Open paper trades2')
    expect(book.textContent).toContain('₹2,100')
    expect(book.textContent).toContain('₹12,250')
    expect(book.textContent).toContain('PT-1')
    expect(book.textContent).toContain('yahoo_live')

    fireEvent.click(screen.getByTestId('paper-mark-button'))
    await waitFor(() => expect(markPaperMock).toHaveBeenCalled())
    expect(await screen.findByTestId('paper-message')).toHaveTextContent('SHORTWEAK: live quote unavailable')

    fireEvent.click(screen.getByTestId('paper-close-PT-1'))
    await waitFor(() => expect(closePaperMock).toHaveBeenCalledWith('PT-1'))
    fireEvent.click(screen.getByTestId('paper-cancel-PT-ARMED'))
    await waitFor(() => expect(cancelPaperMock).toHaveBeenCalledWith('PT-ARMED'))
  })

  it('disables Paper Trade for a plan that is not tradable at the risk budget', async () => {
    const playbook = makePlaybook()
    playbook.longs[0].sizing = {
      ...playbook.longs[0].sizing,
      lots: 0, qty: 0, tradable: false,
      note: '1 lot risk exceeds per-trade budget Rs 5,000; raise capital/risk budget or skip.',
    }
    fetchMock.mockResolvedValue(playbook)
    renderPage()
    await screen.findAllByText('LONGSTRONG')

    expect(screen.getByTestId('paper-trade-LONGSTRONG')).toBeDisabled()
  })

  it('rebuilds with the user capital and risk inputs', async () => {
    fetchMock.mockResolvedValue(makePlaybook())
    renderPage()
    await screen.findAllByText('LONGSTRONG')

    fireEvent.change(screen.getByLabelText('Capital (₹)'), { target: { value: '2500000' } })
    fireEvent.change(screen.getByLabelText('Risk / trade (%)'), { target: { value: '0.4' } })
    fireEvent.change(screen.getByLabelText('Candidates / side'), { target: { value: '2' } })
    fireEvent.click(screen.getByRole('button', { name: 'Build Playbook' }))

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith({
      capital: 2500000, risk_pct: 0.4, per_side: 2,
    }))
  })

  it('renders guards/costs, runs the replay lab and saves the EOD journal', async () => {
    fetchMock.mockResolvedValue(makePlaybook())
    paperMock.mockResolvedValue(bookWithTrades())
    renderPage()
    await screen.findAllByText('LONGSTRONG')

    const book = await screen.findByTestId('paper-book')
    expect(screen.getByTestId('paper-guards').textContent).toContain('kill switch OFF')
    expect(screen.getByTestId('paper-guards').textContent).toContain('13:00 IST')
    expect(book.textContent).toContain('costs ₹350')

    fireEvent.click(screen.getByTestId('paper-journal-button'))
    await waitFor(() => expect(snapshotJournalMock).toHaveBeenCalled())
    expect(await screen.findByTestId('paper-message')).toHaveTextContent('EOD journal saved for 2026-12-29')

    const lab = await screen.findByTestId('replay-lab')
    expect(lab.textContent).toContain('REPLAY ONLY')
    expect(screen.getByTestId('replay-coverage').textContent).toContain('No intraday bars in the local store yet')

    await waitFor(() => expect(replayStatusMock).toHaveBeenCalledWith('real_futures'))
    fireEvent.click(screen.getByTestId('replay-run-button'))
    await waitFor(() => expect(startReplayMock).toHaveBeenCalledWith({ interval: '5m', store: 'real_futures' }))
    expect(await screen.findByText(/Replay completed: 1 trade\(s\), \+1.59R/)).toBeTruthy()
    const result = await screen.findByTestId('replay-result')
    expect(result.textContent).toContain('Replay trades1')
    expect(result.textContent).toContain('100.0%')
    expect(result.textContent).toContain('AAA')
    expect(screen.getByTestId('replay-trade-row-RP-20261228-AAA-LONG')).toBeTruthy()
    fireEvent.click(screen.getByTestId('replay-store-proxy'))
    await waitFor(() => expect(replayStatusMock).toHaveBeenCalledWith('proxy'))
  })
})
