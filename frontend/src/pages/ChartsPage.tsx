import { useEffect, useRef, useState, useCallback, Component, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  createChart,
  ColorType,
  CrosshairMode,
  CandlestickSeries,
  HistogramSeries,
  type IChartApi,
  type ISeriesApi,
  type CandlestickData,
  type HistogramData,
  type Time,
} from 'lightweight-charts'
import { api } from '../api/client'

// -- Error boundary (prevents blank page on chart crash) ----------------------

class ChartErrorBoundary extends Component<
  { children: ReactNode },
  { error: string | null }
> {
  constructor(props: { children: ReactNode }) {
    super(props)
    this.state = { error: null }
  }
  static getDerivedStateFromError(e: unknown) {
    return { error: e instanceof Error ? e.message : String(e) }
  }
  render() {
    if (this.state.error) {
      return (
        <div style={{
          display: 'flex', flexDirection: 'column', alignItems: 'center',
          justifyContent: 'center', height: 400, gap: 12,
          color: '#EF4444', fontSize: 13,
        }}>
          <span style={{ fontSize: 20 }}>Chart Error</span>
          <span style={{ color: '#64748B', fontSize: 11, maxWidth: 400, textAlign: 'center' }}>
            {this.state.error}
          </span>
          <button
            onClick={() => this.setState({ error: null })}
            style={{
              marginTop: 8, padding: '6px 18px', borderRadius: 4,
              border: '1px solid #EF4444', background: 'transparent',
              color: '#EF4444', cursor: 'pointer', fontSize: 12,
            }}
          >
            Retry
          </button>
        </div>
      )
    }
    return this.props.children
  }
}

// -- Types --------------------------------------------------------------------

type Bar = {
  time: string | number   // string 'YYYY-MM-DD' for daily/weekly/monthly; unix seconds for intraday
  open: number
  high: number
  low: number
  close: number
  volume: number
}

type OhlcvResponse = {
  symbol: string
  timeframe: string
  bars: Bar[]
  count: number
  from: string | number | null
  to: string | number | null
}

type Signal = {
  symbol: string
  bull_run_score?: number
  label?: string
  price_score?: number
  sector_flow_score?: number
  deal_score?: number
  corporate_score?: number
  market_regime?: string
  regime_multiplier?: number
  sector?: string
  as_of_date?: string
  ml_bull_run_score?: number | null
  accumulation_score?: number | null
  rotation_signal?: string
  sector_combined?: number
  shp_fii_pct?: number | null
  shp_dii_pct?: number | null
  shp_promoter_pct?: number | null
  shp_quarter?: string
}

type SymbolResult = { SYMBOL: string; COMPANY_NAME: string }

// -- Constants ----------------------------------------------------------------

// Buttons are CANDLE TIMEFRAME selectors, not date-range selectors.
// Intraday (1m/5M/15M/1H): legacy chart provider, max available history.
// Daily+ (1D/1W/1M/3M): served by local bhavcopy daily data, resampled where needed.
// NOTE: '1m' is 1 Minute; '1M' is 1 Month (displayed as 1Mo so they never collide).
const TIMEFRAMES = ['1m', '5M', '15M', '1H', '1D', '1W', '1M', '3M'] as const
type Timeframe = typeof TIMEFRAMES[number]

const INTRADAY_TF = new Set<Timeframe>(['1m', '5M', '15M', '1H'])
const TF_LABEL: Record<Timeframe, string> = {
  '1m': '1m', '5M': '5m', '15M': '15m', '1H': '1H',
  '1D': '1D', '1W': '1W', '1M': '1Mo', '3M': '3M',
}

const COLORS = {
  bg:      '#0A0D14',
  panel:   '#141720',
  border:  '#1E2332',
  text:    '#94A3B8',
  textDim: '#64748B',
  green:   '#22C55E',
  red:     '#EF4444',
  amber:   '#F59E0B',
  blue:    '#3B82F6',
}

const LABEL_COLOR: Record<string, string> = {
  BULL_RUN:     '#22C55E',
  EMERGING:     '#3B82F6',
  WATCHLIST:    '#F59E0B',
  NEUTRAL:      '#64748B',
  ACCUMULATION: '#9575CD',
  MARKDOWN:     '#EF4444',
}

const ROTATION_COLOR: Record<string, string> = {
  EARLY_ROTATION: '#22C55E',
  LEADING:        '#3B82F6',
  MOMENTUM:       '#F59E0B',
  EMERGING:       '#94A3B8',
  LAGGING:        '#64748B',
  DECLINING:      '#EF4444',
}

// -- API helpers --------------------------------------------------------------

const fetchOhlcv = (symbol: string, timeframe: Timeframe): Promise<OhlcvResponse> =>
  api.get('/charts/ohlcv', { params: { symbol, timeframe } }).then(r => r.data)

const fetchSignals = (symbol: string): Promise<Signal> =>
  api.get('/charts/signals', { params: { symbol } }).then(r => r.data)

const fetchSymbols = (q: string): Promise<{ symbols: SymbolResult[] }> =>
  api.get('/charts/symbols', { params: { q } }).then(r => r.data)

// -- Utility ------------------------------------------------------------------

/**
 * Convert the period-END date returned by the backend resample into the
 * period-START date (first day of the candle) for display on the chart.
 *
 *  1W: backend returns Friday  → convert to Monday of that week
 *  1M: backend returns last day of month → convert to 1st of that month
 *  3M: backend returns last day of quarter → convert to 1st of that quarter
 *  All other timeframes: return as-is
 */
function toPeriodStart(dateStr: string, timeframe: Timeframe): string {
  if (timeframe === '1D' || INTRADAY_TF.has(timeframe)) return dateStr
  const d = new Date(dateStr + 'T00:00:00Z')
  if (timeframe === '1W') {
    // getUTCDay(): 0=Sun,1=Mon,...,5=Fri,6=Sat  →  offset back to Monday
    const offset = d.getUTCDay() === 0 ? 6 : d.getUTCDay() - 1
    d.setUTCDate(d.getUTCDate() - offset)
  } else if (timeframe === '1M') {
    d.setUTCDate(1)
  } else if (timeframe === '3M') {
    const qStartMonth = Math.floor(d.getUTCMonth() / 3) * 3
    d.setUTCMonth(qStartMonth, 1)
  }
  return d.toISOString().slice(0, 10)
}

function fmtBarTime(t: string | number | null | undefined): string {
  if (t == null) return ''
  if (typeof t === 'number') {
    return new Date(t * 1000).toLocaleString('en-IN', {
      timeZone: 'Asia/Kolkata',
      day: '2-digit', month: 'short', year: '2-digit',
      hour: '2-digit', minute: '2-digit',
    })
  }
  return t
}

// -- Score bar ----------------------------------------------------------------

function ScoreBar({ label, value, max = 100 }: { label: string; value: number | undefined | null; max?: number }) {
  if (value == null) return null
  const pct = Math.min(Math.max(value / max, 0), 1) * 100
  const color = value >= 70 ? COLORS.green : value >= 40 ? COLORS.amber : COLORS.red
  return (
    <div style={{ marginBottom: 8 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 3 }}>
        <span style={{ fontSize: 10, color: COLORS.textDim }}>{label}</span>
        <span style={{ fontSize: 11, color, fontWeight: 600 }}>{value.toFixed(1)}</span>
      </div>
      <div style={{ height: 3, backgroundColor: COLORS.border, borderRadius: 2 }}>
        <div style={{ width: `${pct}%`, height: '100%', backgroundColor: color, borderRadius: 2, transition: 'width 0.3s' }} />
      </div>
    </div>
  )
}

function Pill({ label, color }: { label: string; color: string }) {
  return (
    <span style={{
      fontSize: 9, fontWeight: 700, letterSpacing: '0.08em',
      padding: '2px 8px', borderRadius: 10,
      backgroundColor: color + '22', color, border: `1px solid ${color}55`,
    }}>
      {label}
    </span>
  )
}

// -- Main page ----------------------------------------------------------------

export function ChartsPage() {
  const [searchParams]              = useSearchParams()
  const initSymbol                  = (searchParams.get('symbol') || 'RELIANCE').toUpperCase()
  const [symbol, setSymbol]         = useState(initSymbol)
  const [inputVal, setInputVal]     = useState(initSymbol)
  const [timeframe, setTimeframe]   = useState<Timeframe>('1D')
  const [showDropdown, setShowDropdown] = useState(false)
  const [searchQ, setSearchQ]       = useState('')
  const [chartError, setChartError] = useState<string | null>(null)

  const chartRef   = useRef<HTMLDivElement>(null)
  const chartApi   = useRef<IChartApi | null>(null)
  const candleRef  = useRef<ISeriesApi<'Candlestick', Time> | null>(null)
  const volumeRef  = useRef<ISeriesApi<'Histogram', Time> | null>(null)
  const barCountRef = useRef<number>(0)

  // Symbol autocomplete
  const { data: symbolData } = useQuery({
    queryKey: ['chart-symbols', searchQ],
    queryFn: () => fetchSymbols(searchQ),
    enabled: showDropdown && searchQ.length > 0,
    staleTime: 30_000,
  })

  // OHLCV data
  const { data: ohlcv, isLoading, isError, error } = useQuery({
    queryKey: ['chart-ohlcv', symbol, timeframe],
    queryFn: () => fetchOhlcv(symbol, timeframe),
    staleTime: 5 * 60_000,
    retry: 1,
  })

  // Intelligence signals
  const { data: signals } = useQuery({
    queryKey: ['chart-signals', symbol],
    queryFn: () => fetchSignals(symbol),
    staleTime: 5 * 60_000,
  })

  // Create chart once -- errors caught via state (useEffect errors bypass ErrorBoundary)
  useEffect(() => {
    if (!chartRef.current) return
    setChartError(null)

    let chart: IChartApi | null = null
    try {
      chart = createChart(chartRef.current, {
        autoSize: true,
        layout: {
          background: { type: ColorType.Solid, color: COLORS.bg },
          attributionLogo: false,
          textColor: COLORS.text,
          fontSize: 11,
          fontFamily: 'monospace',
        },
        grid: {
          vertLines: { color: COLORS.border },
          horzLines: { color: COLORS.border },
        },
        crosshair: {
          mode: CrosshairMode.Normal,
          vertLine: { labelBackgroundColor: '#1E2332' },
          horzLine: { labelBackgroundColor: '#1E2332' },
        },
        rightPriceScale: { borderColor: COLORS.border },
        timeScale: {
          borderColor: COLORS.border,
          timeVisible: false,
          secondsVisible: false,
        },
        handleScroll: true,
        handleScale: true,
      })

      const candles = chart.addSeries(CandlestickSeries, {
        upColor:       COLORS.green,
        downColor:     COLORS.red,
        borderVisible: false,
        wickUpColor:   COLORS.green,
        wickDownColor: COLORS.red,
      })

      const volume = chart.addSeries(HistogramSeries, {
        priceScaleId: 'vol',
      })
      volume.priceScale().applyOptions({
        scaleMargins: { top: 0.82, bottom: 0 },
      })

      chartApi.current  = chart
      candleRef.current = candles
      volumeRef.current = volume
    } catch (e) {
      setChartError(e instanceof Error ? e.message : String(e))
      chart?.remove()
    }

    return () => {
      chartApi.current?.remove()
      chartApi.current  = null
      candleRef.current = null
      volumeRef.current = null
    }
  }, [])

  // Default bars to show per timeframe so recent data fills the screen on load
  const DEFAULT_BARS: Record<Timeframe, number> = {
    '1m': 200, '5M': 200, '15M': 200, '1H': 180,
    '1D': 180, '1W': 52, '1M': 24, '3M': 16,
  }

  // Toggle time visibility: show HH:MM only for intraday candles
  useEffect(() => {
    chartApi.current?.applyOptions({
      timeScale: {
        timeVisible:    INTRADAY_TF.has(timeframe),
        secondsVisible: false,
      },
    })
  }, [timeframe])

  // Update chart data when ohlcv response changes
  useEffect(() => {
    if (!ohlcv || !candleRef.current || !volumeRef.current) return
    try {
      const bars = ohlcv.bars

      const candles: CandlestickData<Time>[] = bars.map(b => ({
        time:  (typeof b.time === 'string'
          ? toPeriodStart(b.time, timeframe)
          : b.time) as Time,
        open:  b.open,
        high:  b.high,
        low:   b.low,
        close: b.close,
      }))

      const volumes: HistogramData<Time>[] = bars.map(b => ({
        time:  (typeof b.time === 'string'
          ? toPeriodStart(b.time, timeframe)
          : b.time) as Time,
        value: b.volume ?? 0,
        color: b.close >= b.open ? COLORS.green + '66' : COLORS.red + '66',
      }))

      candleRef.current.setData(candles)
      volumeRef.current.setData(volumes)

      // Scroll to the last bar and show a sensible default window
      // so candles fill the screen rather than showing 30 years compressed
      const n = candles.length
      barCountRef.current = n
      const show = DEFAULT_BARS[timeframe] ?? 180
      if (n > 0 && chartApi.current) {
        chartApi.current.timeScale().setVisibleLogicalRange({
          from: Math.max(0, n - show),
          to:   n + 3,   // small right margin after last candle
        })
      }
    } catch (e) {
      setChartError(e instanceof Error ? e.message : String(e))
    }
  }, [ohlcv, timeframe])

  const resetChart = useCallback(() => {
    if (!chartApi.current) return
    const n = barCountRef.current
    const show = DEFAULT_BARS[timeframe] ?? 180
    chartApi.current.timeScale().setVisibleLogicalRange({
      from: Math.max(0, n - show),
      to:   n + 3,
    })
  }, [timeframe])

  const handleSymbolSelect = useCallback((sym: string) => {
    setSymbol(sym)
    setInputVal(sym)
    setShowDropdown(false)
    setSearchQ('')
  }, [])

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const v = e.target.value.toUpperCase()
    setInputVal(v)
    setSearchQ(v)
    setShowDropdown(true)
  }

  const handleInputKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      const v = inputVal.trim().toUpperCase()
      if (v) handleSymbolSelect(v)
    }
    if (e.key === 'Escape') setShowDropdown(false)
  }

  const latestBar  = ohlcv?.bars.at(-1)
  const prevBar    = ohlcv?.bars.at(-2)
  const priceChange = latestBar && prevBar
    ? ((latestBar.close - prevBar.close) / prevBar.close) * 100
    : null

  const isIntraday = INTRADAY_TF.has(timeframe)

  return (
  <ChartErrorBoundary>
    <div style={{ display: 'flex', gap: 16, height: 'calc(100vh - 120px)' }}>

      {/* -- Left: chart area -- */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 12, minWidth: 0 }}>

        {/* Toolbar */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>

          {/* Symbol search */}
          <div style={{ position: 'relative' }}>
            <input
              value={inputVal}
              onChange={handleInputChange}
              onKeyDown={handleInputKeyDown}
              onFocus={() => { setShowDropdown(true); setSearchQ(inputVal) }}
              onBlur={() => setTimeout(() => setShowDropdown(false), 150)}
              placeholder="Symbol..."
              style={{
                backgroundColor: COLORS.panel, border: `1px solid ${COLORS.border}`,
                color: '#E2E8F0', padding: '6px 12px', borderRadius: 4,
                fontSize: 13, fontFamily: 'monospace', fontWeight: 700,
                width: 140, outline: 'none',
              }}
            />
            {showDropdown && symbolData?.symbols && symbolData.symbols.length > 0 && (
              <div style={{
                position: 'absolute', top: '100%', left: 0, zIndex: 100, marginTop: 2,
                backgroundColor: '#1A1F2E', border: `1px solid ${COLORS.border}`,
                borderRadius: 4, minWidth: 240, maxHeight: 280, overflowY: 'auto',
              }}>
                {symbolData.symbols.map(s => (
                  <div
                    key={s.SYMBOL}
                    onMouseDown={() => handleSymbolSelect(s.SYMBOL)}
                    style={{
                      padding: '7px 12px', cursor: 'pointer', fontSize: 11,
                      borderBottom: `1px solid ${COLORS.border}30`,
                    }}
                    onMouseEnter={e => (e.currentTarget.style.backgroundColor = COLORS.border)}
                    onMouseLeave={e => (e.currentTarget.style.backgroundColor = 'transparent')}
                  >
                    <span style={{ color: '#E2E8F0', fontWeight: 700 }}>{s.SYMBOL}</span>
                    <span style={{ color: COLORS.textDim, marginLeft: 8 }}>{s.COMPANY_NAME}</span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Price display */}
          {latestBar && (
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
              <span style={{ fontSize: 20, fontWeight: 700, color: '#E2E8F0', fontFamily: 'monospace' }}>
                {latestBar.close.toFixed(2)}
              </span>
              {priceChange != null && (
                <span style={{ fontSize: 12, color: priceChange >= 0 ? COLORS.green : COLORS.red, fontWeight: 600 }}>
                  {priceChange >= 0 ? '+' : ''}{priceChange.toFixed(2)}%
                </span>
              )}
            </div>
          )}

          {/* Timeframe selector + Reset */}
          <div style={{ display: 'flex', gap: 4, marginLeft: 'auto', alignItems: 'center' }}>
            {/* Intraday candle timeframes */}
            {(['1m', '5M', '15M', '1H'] as Timeframe[]).map(tf => (
              <button
                key={tf}
                onClick={() => setTimeframe(tf)}
                title={tf === '1m' ? '1 minute candles' : undefined}
                style={{
                  padding: '4px 10px', borderRadius: 4, fontSize: 11, cursor: 'pointer',
                  border: `1px solid ${timeframe === tf ? COLORS.blue : COLORS.border}`,
                  backgroundColor: timeframe === tf ? COLORS.blue + '22' : 'transparent',
                  color: timeframe === tf ? COLORS.blue : COLORS.textDim,
                  fontWeight: timeframe === tf ? 700 : 400,
                }}
              >
                {TF_LABEL[tf]}
              </button>
            ))}

            {/* Separator: intraday vs daily+ */}
            <div style={{ width: 1, height: 18, backgroundColor: COLORS.border, margin: '0 2px' }} />

            {/* Daily+ candle timeframes */}
            {(['1D', '1W', '1M', '3M'] as Timeframe[]).map(tf => (
              <button
                key={tf}
                onClick={() => setTimeframe(tf)}
                title={tf === '1M' ? '1 month candles' : undefined}
                style={{
                  padding: '4px 10px', borderRadius: 4, fontSize: 11, cursor: 'pointer',
                  border: `1px solid ${timeframe === tf ? COLORS.green : COLORS.border}`,
                  backgroundColor: timeframe === tf ? COLORS.green + '22' : 'transparent',
                  color: timeframe === tf ? COLORS.green : COLORS.textDim,
                  fontWeight: timeframe === tf ? 700 : 400,
                }}
              >
                {TF_LABEL[tf]}
              </button>
            ))}

            {/* Reset: restores chart to fit-all view */}
            <button
              onClick={resetChart}
              title="Reset chart to default view"
              style={{
                marginLeft: 6, padding: '4px 10px', borderRadius: 4, fontSize: 11, cursor: 'pointer',
                border: `1px solid ${COLORS.border}`,
                backgroundColor: 'transparent',
                color: COLORS.textDim,
              }}
            >
              Reset
            </button>
          </div>
        </div>

        {/* Chart container */}
        <div
          style={{
            flex: 1, borderRadius: 6, overflow: 'hidden',
            border: `1px solid ${COLORS.border}`,
            backgroundColor: COLORS.bg,
            position: 'relative', minHeight: 300,
          }}
        >
          {chartError && (
            <div style={{
              position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
              alignItems: 'center', justifyContent: 'center', gap: 8, zIndex: 20, backgroundColor: COLORS.bg,
            }}>
              <span style={{ color: COLORS.red, fontSize: 14, fontWeight: 700 }}>Chart Error</span>
              <span style={{ color: COLORS.textDim, fontSize: 11, maxWidth: 360, textAlign: 'center' }}>
                {chartError}
              </span>
              <button
                onClick={() => { setChartError(null); window.location.reload() }}
                style={{
                  marginTop: 8, padding: '5px 16px', borderRadius: 4,
                  border: `1px solid ${COLORS.red}`, background: 'transparent',
                  color: COLORS.red, cursor: 'pointer', fontSize: 11,
                }}
              >
                Reload page
              </button>
            </div>
          )}
          {!chartError && isLoading && (
            <div style={{
              position: 'absolute', inset: 0, display: 'flex', alignItems: 'center',
              justifyContent: 'center', color: COLORS.textDim, zIndex: 10, backgroundColor: COLORS.bg,
            }}>
              Loading {symbol} ({timeframe})...
            </div>
          )}
          {!chartError && isError && (
            <div style={{
              position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
              alignItems: 'center', justifyContent: 'center', gap: 8, zIndex: 10, backgroundColor: COLORS.bg,
            }}>
              <span style={{ color: COLORS.red, fontSize: 13 }}>
                Failed to load {symbol} ({timeframe})
              </span>
              <span style={{ color: COLORS.textDim, fontSize: 11 }}>
                {isIntraday
                  ? 'Intraday data may not be available for this symbol'
                  : (error as Error)?.message ?? 'NSE API error -- try again'}
              </span>
            </div>
          )}
          <div ref={chartRef} style={{ width: '100%', height: '100%' }} />
        </div>

        {/* Bar info footer */}
        {latestBar && (
          <div style={{ display: 'flex', gap: 20, fontSize: 11, color: COLORS.textDim }}>
            <span>O <span style={{ color: '#E2E8F0' }}>{latestBar.open.toFixed(2)}</span></span>
            <span>H <span style={{ color: COLORS.green }}>{latestBar.high.toFixed(2)}</span></span>
            <span>L <span style={{ color: COLORS.red }}>{latestBar.low.toFixed(2)}</span></span>
            <span>C <span style={{ color: '#E2E8F0' }}>{latestBar.close.toFixed(2)}</span></span>
            <span>Vol <span style={{ color: '#E2E8F0' }}>{(latestBar.volume / 1e6).toFixed(2)}M</span></span>
            {ohlcv && (
              <span style={{ marginLeft: 'auto' }}>
                {ohlcv.count} bars | {fmtBarTime(ohlcv.from)} to {fmtBarTime(ohlcv.to)}
              </span>
            )}
          </div>
        )}
      </div>

      {/* -- Right: Intelligence panel -- */}
      <div style={{
        width: 220, flexShrink: 0, display: 'flex', flexDirection: 'column', gap: 10, overflowY: 'auto',
      }}>

        {/* Symbol header */}
        <div style={{ padding: '12px 14px', backgroundColor: COLORS.panel, borderRadius: 6, border: `1px solid ${COLORS.border}` }}>
          <div style={{ fontSize: 16, fontWeight: 700, color: '#E2E8F0', fontFamily: 'monospace' }}>{symbol}</div>
          {signals?.sector && <div style={{ fontSize: 10, color: COLORS.textDim, marginTop: 2 }}>{signals.sector}</div>}
          <div style={{ display: 'flex', gap: 6, marginTop: 8, flexWrap: 'wrap' }}>
            {signals?.label && <Pill label={signals.label} color={LABEL_COLOR[signals.label] ?? COLORS.textDim} />}
            {signals?.rotation_signal && <Pill label={signals.rotation_signal} color={ROTATION_COLOR[signals.rotation_signal] ?? COLORS.textDim} />}
          </div>
        </div>

        {/* Bull Run Scores */}
        {signals && (
          <div style={{ padding: '12px 14px', backgroundColor: COLORS.panel, borderRadius: 6, border: `1px solid ${COLORS.border}` }}>
            <div style={{ fontSize: 9, letterSpacing: '0.1em', color: COLORS.textDim, marginBottom: 10 }}>BULL RUN SCORES</div>
            <ScoreBar label="Overall Score"    value={signals.bull_run_score} />
            <ScoreBar label="Price Momentum"   value={signals.price_score} />
            <ScoreBar label="Sector Flow"      value={signals.sector_flow_score} />
            <ScoreBar label="Institutional"    value={signals.deal_score} />
            <ScoreBar label="Corporate Events" value={signals.corporate_score} />
            {signals.as_of_date && (
              <div style={{ fontSize: 9, color: COLORS.textDim, marginTop: 8 }}>as of {signals.as_of_date}</div>
            )}
          </div>
        )}

        {/* ML Scores */}
        {signals && (signals.ml_bull_run_score != null || signals.accumulation_score != null) && (
          <div style={{ padding: '12px 14px', backgroundColor: COLORS.panel, borderRadius: 6, border: `1px solid ${COLORS.border}` }}>
            <div style={{ fontSize: 9, letterSpacing: '0.1em', color: COLORS.textDim, marginBottom: 10 }}>ML SCORES</div>
            <ScoreBar label="Bull Run (ML)"    value={signals.ml_bull_run_score} />
            <ScoreBar label="Accumulation"     value={signals.accumulation_score} />
          </div>
        )}

        {/* Sector Signal */}
        {signals?.sector_combined != null && (
          <div style={{ padding: '12px 14px', backgroundColor: COLORS.panel, borderRadius: 6, border: `1px solid ${COLORS.border}` }}>
            <div style={{ fontSize: 9, letterSpacing: '0.1em', color: COLORS.textDim, marginBottom: 10 }}>SECTOR SIGNAL</div>
            <ScoreBar label="Sector Combined"  value={signals.sector_combined} max={10} />
            {signals.rotation_signal && (
              <div style={{ fontSize: 10, color: ROTATION_COLOR[signals.rotation_signal] ?? COLORS.textDim, marginTop: 6 }}>
                {signals.rotation_signal}
              </div>
            )}
          </div>
        )}

        {/* Shareholding */}
        {signals && (signals.shp_fii_pct != null || signals.shp_promoter_pct != null) && (
          <div style={{ padding: '12px 14px', backgroundColor: COLORS.panel, borderRadius: 6, border: `1px solid ${COLORS.border}` }}>
            <div style={{ fontSize: 9, letterSpacing: '0.1em', color: COLORS.textDim, marginBottom: 10 }}>
              SHAREHOLDING {signals.shp_quarter && `(${signals.shp_quarter})`}
            </div>
            {[
              { label: 'Promoter', value: signals.shp_promoter_pct },
              { label: 'FII',      value: signals.shp_fii_pct },
              { label: 'DII',      value: signals.shp_dii_pct },
            ].map(({ label, value }) => value != null ? (
              <div key={label} style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 5 }}>
                <span style={{ fontSize: 10, color: COLORS.textDim }}>{label}</span>
                <span style={{ fontSize: 11, color: '#E2E8F0', fontWeight: 600 }}>{value.toFixed(2)}%</span>
              </div>
            ) : null)}
          </div>
        )}

        {/* Regime */}
        {signals?.market_regime && (
          <div style={{ padding: '12px 14px', backgroundColor: COLORS.panel, borderRadius: 6, border: `1px solid ${COLORS.border}` }}>
            <div style={{ fontSize: 9, letterSpacing: '0.1em', color: COLORS.textDim, marginBottom: 6 }}>MARKET REGIME</div>
            <div style={{ fontSize: 11, color: '#E2E8F0' }}>{signals.market_regime}</div>
            {signals.regime_multiplier != null && (
              <div style={{ fontSize: 10, color: COLORS.textDim, marginTop: 4 }}>
                Multiplier: x{signals.regime_multiplier.toFixed(2)}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  </ChartErrorBoundary>
  )
}
