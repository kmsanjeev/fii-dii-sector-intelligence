/**
 * SharedPriceChart — the platform's in-page lightweight-charts candlestick chart.
 *
 * Extracted from StocksPage (8 timeframes, Reset, Snapshot, OHLCV footer,
 * crosshair, corporate-action markers) so the Stocks page and the RSI Cross
 * workspace use the exact same chart instead of KLineChart Pro.
 *
 * RSI mode (`mode="rsi_futures"`) adds an RSI(14) + SMA(14-of-RSI) lower pane
 * and cross markers from `/api/charts/ohlcv?mode=rsi_futures`; intraday buttons
 * are hidden because RSI futures data is EOD only.
 */
import {
  useEffect, useRef, useState, useCallback,
  Component, type ReactNode,
} from 'react'
import {
  createChart, ColorType, CrosshairMode, CandlestickSeries, HistogramSeries, LineSeries, LineStyle,
  createSeriesMarkers,
  type IChartApi, type ISeriesApi, type CandlestickData,
  type HistogramData, type LineData, type ISeriesMarkersPluginApi, type SeriesMarker, type Time,
} from 'lightweight-charts'
import { api } from '../../api/client'
import { T, FIELD_LBL } from '../../styles/tokens'

// NOTE: '1M' (uppercase) is 1 Month (legacy API token); '1m' (lowercase) is
// 1 Minute.  UI buttons display mapped labels so the two are never confused.
export type TF = '1m' | '5M' | '15M' | '1H' | '1D' | '1W' | '1M' | '3M'
export const INTRADAY = new Set<TF>(['1m', '5M', '15M', '1H'])
export const TF_DAILY: TF[] = ['1D', '1W', '1M', '3M']
export const TF_INTRA: TF[] = ['1m', '5M', '15M', '1H']
export const TF_LABEL: Record<TF, string> = {
  '1m': '1m', '5M': '5m', '15M': '15m', '1H': '1H',
  '1D': '1D', '1W': '1W', '1M': '1Mo', '3M': '3M',
}

export type OhlcvBar = {
  time: string | number
  open: number
  high: number
  low: number
  close: number
  volume: number
  rsi?: number | null
  rsi_ma?: number | null
  cross_up?: boolean
  cross_dn?: boolean
  oi?: number | null
  roll?: boolean
  contract_expiry?: string
}

export type OhlcvResponse = {
  bars: OhlcvBar[]
  count: number
  from: string | number | null
  to: string | number | null
  mode?: string
  indicator?: { rsi: number; ma: number }
  supported_timeframes?: string[]
  unavailable_reason?: string | null
  source?: 'broker_mcp' | 'yfinance' | string
  provider?: string | null
  provider_label?: string | null
  fallback_reason?: string | null
}

export type ChartCorpAction = {
  action_type: string
  ex_date: string
  dividend_rs?: number | null
  bonus_ratio?: number | null
  split_new_fv?: number | null
}

const P = {
  bg: T.bg,
  panel: T.panel,
  cell: T.cell,
  border: T.border,
  litBdr: T.borderHi,
  text: T.text,
  h1: T.h1,
  sub: T.textSub,
  dim: T.muted,
  green: T.green,
  red: T.red,
  blue: T.blue,
  amber: T.amber,
  purple: T.purple,
  teal: T.teal,
}

const LABEL: React.CSSProperties = { ...FIELD_LBL }
const DEFAULT_BARS: Record<TF, number> = { '1m': 200, '5M': 200, '15M': 200, '1H': 180, '1D': 180, '1W': 52, '1M': 24, '3M': 16 }

export function toPeriodStart(dateStr: string, tf: TF): string {
  if (tf === '1D' || INTRADAY.has(tf)) return dateStr
  const d = new Date(dateStr + 'T00:00:00Z')
  if (tf === '1W') { const o = d.getUTCDay() === 0 ? 6 : d.getUTCDay() - 1; d.setUTCDate(d.getUTCDate() - o) }
  else if (tf === '1M') d.setUTCDate(1)
  else if (tf === '3M') d.setUTCMonth(Math.floor(d.getUTCMonth() / 3) * 3, 1)
  return d.toISOString().slice(0, 10)
}

export function fmtOhlcTime(t: string | number | null | undefined): string {
  if (t == null) return ''
  if (typeof t === 'number')
    return new Date(t * 1000).toLocaleString('en-IN', {
      timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', year: '2-digit', hour: '2-digit', minute: '2-digit',
    })
  return t
}

export function fetchChartOhlcv(
  symbol: string,
  tf: TF,
  mode: 'cash' | 'rsi_futures' = 'cash',
): Promise<OhlcvResponse> {
  const params: Record<string, string> = { symbol, timeframe: tf }
  if (mode === 'rsi_futures') params.mode = 'rsi_futures'
  return api.get<OhlcvResponse>('/charts/ohlcv', { params }).then(r => r.data)
}

class ChartBoundary extends Component<{ children: ReactNode }, { err: string | null }> {
  constructor(props: { children: ReactNode }) { super(props); this.state = { err: null } }
  static getDerivedStateFromError(e: unknown) { return { err: e instanceof Error ? e.message : String(e) } }
  render() {
    if (this.state.err) return (
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', height: '100%', gap: 12, color: P.red }}>
        <span style={{ fontWeight: 700 }}>Chart Error</span>
        <span style={{ color: P.sub, fontSize: 11 }}>{this.state.err}</span>
        <button onClick={() => this.setState({ err: null })} style={{ padding: '4px 14px', border: `1px solid ${P.red}`, background: 'transparent', color: P.red, cursor: 'pointer', borderRadius: 4 }}>Retry</button>
      </div>
    )
    return this.props.children
  }
}

export type SharedPriceChartProps = {
  symbol: string
  timeframe: TF
  onTimeframeChange: (tf: TF) => void
  ohlcv?: OhlcvResponse
  isLoading?: boolean
  isError?: boolean
  errorMessage?: string
  mode?: 'cash' | 'rsi_futures'
  corpActions?: ChartCorpAction[] | null
  showFullChart?: boolean
  onFullChart?: (tf: TF) => void
  height?: number
  showRsiPane?: boolean
}

export function SharedPriceChart({
  symbol,
  timeframe: tf,
  onTimeframeChange,
  ohlcv,
  isLoading = false,
  isError = false,
  errorMessage,
  mode = 'cash',
  corpActions = null,
  showFullChart = false,
  onFullChart,
  height = 400,
  showRsiPane = false,
}: SharedPriceChartProps) {
  const [chartErr, setChartErr] = useState<string | null>(null)
  const [chartKey, setChartKey] = useState(0)
  const [snapFlash, setSnapFlash] = useState(false)
  const [hoverBar, setHoverBar] = useState<{
    time: Time; open: number; high: number; low: number; close: number; volume: number
    rsi?: number | null; rsi_ma?: number | null
  } | null>(null)

  const chartDiv  = useRef<HTMLDivElement>(null)
  const chartApi  = useRef<IChartApi | null>(null)
  const candleRef = useRef<ISeriesApi<'Candlestick', Time> | null>(null)
  const volRef    = useRef<ISeriesApi<'Histogram', Time> | null>(null)
  const rsiRef    = useRef<ISeriesApi<'Line', Time> | null>(null)
  const maRef     = useRef<ISeriesApi<'Line', Time> | null>(null)
  const markerRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null)
  const barCount  = useRef(0)

  const latestOhlcvRef = useRef<OhlcvResponse | undefined>(undefined)
  const latestTfRef = useRef<TF>(tf)
  const rsiEnabled = showRsiPane || mode === 'rsi_futures'

  // Render-phase snapshot refs so chart init always reads current data (StrictMode safe).
  latestOhlcvRef.current = ohlcv
  latestTfRef.current = tf

  const barTime = useCallback((t: string | number, tfNow: TF) => (
    typeof t === 'string' ? toPeriodStart(t, tfNow) : t
  ) as Time, [])

  const applyData = useCallback((data: OhlcvResponse | undefined, tfNow: TF) => {
    if (!data?.bars || !candleRef.current || !volRef.current) return
    const bars = data.bars
    const cs: CandlestickData<Time>[] = bars.map(b => ({
      time: barTime(b.time, tfNow),
      open: b.open, high: b.high, low: b.low, close: b.close,
    }))
    const vs: HistogramData<Time>[] = bars.map(b => ({
      time: barTime(b.time, tfNow),
      value: b.volume ?? 0,
      color: b.close >= b.open ? P.green + '55' : P.red + '55',
    }))
    candleRef.current.setData(cs)
    volRef.current.setData(vs)
    if (rsiRef.current && maRef.current) {
      const rsiData: LineData<Time>[] = bars
        .filter(b => b.rsi != null)
        .map(b => ({ time: barTime(b.time, tfNow), value: Number(b.rsi) }))
      const maData: LineData<Time>[] = bars
        .filter(b => b.rsi_ma != null)
        .map(b => ({ time: barTime(b.time, tfNow), value: Number(b.rsi_ma) }))
      rsiRef.current.setData(rsiData)
      maRef.current.setData(maData)
    }
    barCount.current = cs.length
    if (cs.length > 0 && chartApi.current) {
      chartApi.current.timeScale().setVisibleLogicalRange({
        from: Math.max(0, cs.length - DEFAULT_BARS[tfNow]),
        to: cs.length + 3,
      })
    }
  }, [barTime])

  // Create/recreate chart when symbol/mode/pane layout changes.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!chartDiv.current || !symbol) return
    setChartErr(null)
    let chart: IChartApi | null = null
    try {
      chart = createChart(chartDiv.current, {
        autoSize: true,
        layout: { background: { type: ColorType.Solid, color: P.bg }, textColor: P.sub, fontSize: 10, fontFamily: 'monospace' },
        grid: { vertLines: { color: P.border }, horzLines: { color: P.border } },
        crosshair: {
          mode: CrosshairMode.Normal,
          vertLine: { labelBackgroundColor: P.cell },
          horzLine: { labelBackgroundColor: P.cell },
        },
        rightPriceScale: { borderColor: P.border },
        timeScale: { borderColor: P.border, timeVisible: false, secondsVisible: false },
        handleScroll: true, handleScale: true,
      })
      const candles = chart.addSeries(CandlestickSeries, {
        upColor: P.green, downColor: P.red, borderVisible: false, wickUpColor: P.green, wickDownColor: P.red,
        priceLineVisible: false,
      })
      const vol = chart.addSeries(HistogramSeries, {
        priceScaleId: 'vol',
        lastValueVisible: false,
        priceLineVisible: false,
      })
      vol.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } })
      markerRef.current = createSeriesMarkers(candles)
      let rsiSeries: ISeriesApi<'Line', Time> | null = null
      let maSeries: ISeriesApi<'Line', Time> | null = null
      if (rsiEnabled) {
        rsiSeries = chart.addSeries(LineSeries, {
          color: '#A855F7', lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
        }, 1)
        maSeries = chart.addSeries(LineSeries, {
          color: P.amber, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
        }, 1)
        for (const level of [30, 50, 70]) {
          rsiSeries.createPriceLine({
            price: level,
            color: level === 50 ? P.border : P.litBdr,
            lineWidth: 1,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: false,
            title: '',
          })
        }
        try { chart.panes()[1]?.setHeight(112) } catch { /* pane API optional */ }
      }
      chartApi.current = chart
      candleRef.current = candles
      volRef.current = vol
      rsiRef.current = rsiSeries
      maRef.current = maSeries
      setChartKey(k => k + 1)

      chart.subscribeCrosshairMove(param => {
        if (!param.time) { setHoverBar(null); return }
        const cs = param.seriesData.get(candles) as CandlestickData<Time> | undefined
        const vs = param.seriesData.get(vol) as HistogramData<Time> | undefined
        if (!cs) { setHoverBar(null); return }
        const rs = rsiSeries ? (param.seriesData.get(rsiSeries) as LineData<Time> | undefined) : undefined
        const ms = maSeries ? (param.seriesData.get(maSeries) as LineData<Time> | undefined) : undefined
        setHoverBar({
          time: param.time as Time,
          open: cs.open, high: cs.high, low: cs.low, close: cs.close,
          volume: vs?.value ?? 0,
          rsi: rs?.value ?? null,
          rsi_ma: ms?.value ?? null,
        })
      })

      const snap = latestOhlcvRef.current
      if (snap?.bars?.length) {
        const tfNow = latestTfRef.current
        const bars = snap.bars
        candles.setData(bars.map(b => ({
          time: (typeof b.time === 'string' ? toPeriodStart(b.time, tfNow) : b.time) as Time,
          open: b.open, high: b.high, low: b.low, close: b.close,
        })))
        vol.setData(bars.map(b => ({
          time: (typeof b.time === 'string' ? toPeriodStart(b.time, tfNow) : b.time) as Time,
          value: b.volume ?? 0,
          color: b.close >= b.open ? P.green + '55' : P.red + '55',
        })))
        if (rsiSeries && maSeries) {
          rsiSeries.setData(bars.filter(b => b.rsi != null).map(b => ({
            time: (typeof b.time === 'string' ? toPeriodStart(b.time, tfNow) : b.time) as Time,
            value: Number(b.rsi),
          })))
          maSeries.setData(bars.filter(b => b.rsi_ma != null).map(b => ({
            time: (typeof b.time === 'string' ? toPeriodStart(b.time, tfNow) : b.time) as Time,
            value: Number(b.rsi_ma),
          })))
        }
        barCount.current = bars.length
        if (bars.length > 0) {
          chart.timeScale().setVisibleLogicalRange({
            from: Math.max(0, bars.length - DEFAULT_BARS[tfNow]),
            to: bars.length + 3,
          })
        }
      }
    } catch (e) {
      setChartErr(e instanceof Error ? e.message : String(e))
      chart?.remove()
    }
    return () => {
      chartApi.current?.remove()
      chartApi.current = null
      candleRef.current = null
      volRef.current = null
      rsiRef.current = null
      maRef.current = null
      markerRef.current = null
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol, mode, rsiEnabled])

  useEffect(() => {
    chartApi.current?.applyOptions({ timeScale: { timeVisible: INTRADAY.has(tf), secondsVisible: false } })
  }, [tf])

  useEffect(() => {
    if (!ohlcv || !candleRef.current || !volRef.current) return
    try {
      applyData(ohlcv, tf)
    } catch (e) {
      setChartErr(e instanceof Error ? e.message : String(e))
    }
  }, [ohlcv, tf, chartKey, applyData])

  // Markers: RSI cross markers in rsi mode, corporate-action markers in cash mode.
  useEffect(() => {
    if (!markerRef.current) return
    try {
      if (mode === 'rsi_futures') {
        // Keep the chart readable: only the most recent crosses as unlabeled arrows.
        const rawMarkers: Array<{ time: Time; direction: 'up' | 'down' }> = []
        for (const b of ohlcv?.bars ?? []) {
          if (b.cross_up) rawMarkers.push({ time: barTime(b.time, tf), direction: 'up' })
          if (b.cross_dn) rawMarkers.push({ time: barTime(b.time, tf), direction: 'down' })
        }
        rawMarkers.sort((a, b) => String(a.time).localeCompare(String(b.time)))
        const recent = rawMarkers.slice(-10)
        const markers: SeriesMarker<Time>[] = recent.map(item => ({
          time: item.time,
          position: item.direction === 'up' ? 'belowBar' as const : 'aboveBar' as const,
          color: item.direction === 'up' ? P.green : P.red,
          shape: item.direction === 'up' ? 'arrowUp' as const : 'arrowDown' as const,
          size: 1,
        }))
        markerRef.current.setMarkers(markers)
        return
      }
      if (!corpActions?.length) {
        markerRef.current.setMarkers([])
        return
      }
      const CA_MARKER_CFG: Record<string, { color: string; text: string }> = {
        DIVIDEND: { color: P.amber, text: 'D' },
        BONUS: { color: P.green, text: 'B' },
        SPLIT: { color: P.blue, text: 'S' },
        BUYBACK: { color: P.purple, text: '$' },
        RIGHTS: { color: P.teal, text: 'R' },
      }
      const markers: SeriesMarker<Time>[] = corpActions
        .filter(a => CA_MARKER_CFG[a.action_type])
        .map(a => {
          const cfg = CA_MARKER_CFG[a.action_type]
          const dateStr = a.ex_date.slice(0, 10)
          const label = a.action_type === 'DIVIDEND' && a.dividend_rs != null
            ? `Div ₹${a.dividend_rs}`
            : a.action_type === 'BONUS' && a.bonus_ratio != null
            ? `Bonus ${a.bonus_ratio}:1`
            : a.action_type === 'SPLIT' && a.split_new_fv != null
            ? `Split FV ${a.split_new_fv}`
            : cfg.text
          return {
            time: dateStr as Time,
            position: 'belowBar' as const,
            color: cfg.color,
            shape: 'circle' as const,
            text: label,
            size: 0.8,
          }
        })
        .sort((a, b) => String(a.time).localeCompare(String(b.time)))
      markerRef.current.setMarkers(markers)
    } catch { /* markers are cosmetic - ignore failures */ }
  }, [ohlcv, corpActions, chartKey, mode, tf, barTime])

  const resetChart = useCallback(() => {
    if (!chartApi.current) return
    chartApi.current.timeScale().setVisibleLogicalRange({
      from: Math.max(0, barCount.current - DEFAULT_BARS[tf]),
      to: barCount.current + 3,
    })
  }, [tf])

  const takeSnapshot = useCallback(() => {
    if (!chartApi.current || !symbol) return
    try {
      const canvas = chartApi.current.takeScreenshot()
      const a = document.createElement('a')
      a.href = canvas.toDataURL('image/png')
      a.download = `${symbol.toUpperCase()}-${tf}-${new Date().toISOString().slice(0, 10)}.png`
      document.body.appendChild(a); a.click(); document.body.removeChild(a)
      setSnapFlash(true); setTimeout(() => setSnapFlash(false), 800)
    } catch { /* ignore -- chart not ready */ }
  }, [symbol, tf])

  const latest = ohlcv?.bars.at(-1)
  const shown = hoverBar ?? (latest ? {
    time: latest.time as Time,
    open: latest.open, high: latest.high, low: latest.low, close: latest.close,
    volume: latest.volume ?? 0,
    rsi: latest.rsi ?? null,
    rsi_ma: latest.rsi_ma ?? null,
  } : null)
  const canShowIntraday = mode !== 'rsi_futures'

  return (
    <div style={{ background: P.panel, border: `1px solid ${P.border}`, borderRadius: 8, overflow: 'hidden' }}>
      {/* Chart toolbar */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 14px', borderBottom: `1px solid ${P.border}`, flexWrap: 'wrap' }}>
        <span style={{ ...LABEL, marginRight: 4 }}>Chart</span>
        {canShowIntraday && (
          <>
            <div style={{ display: 'flex', gap: 3 }}>
              {TF_INTRA.map(t_ => (
                <button key={t_} onClick={() => onTimeframeChange(t_)} title={t_ === '1m' ? '1 minute candles' : undefined} style={{
                  padding: '4px 9px', borderRadius: 4, fontSize: 10, cursor: 'pointer',
                  border: `1px solid ${tf === t_ ? P.blue : P.border}`,
                  background: tf === t_ ? P.blue + '22' : 'transparent',
                  color: tf === t_ ? P.blue : P.sub, fontWeight: tf === t_ ? 700 : 400,
                }}>{TF_LABEL[t_]}</button>
              ))}
            </div>
            <div style={{ width: 1, height: 16, background: P.border }} />
          </>
        )}
        <div style={{ display: 'flex', gap: 3 }}>
          {TF_DAILY.map(t_ => (
            <button key={t_} onClick={() => onTimeframeChange(t_)} title={t_ === '1M' ? '1 month candles' : undefined} style={{
              padding: '4px 9px', borderRadius: 4, fontSize: 10, cursor: 'pointer',
              border: `1px solid ${tf === t_ ? P.green : P.border}`,
              background: tf === t_ ? P.green + '22' : 'transparent',
              color: tf === t_ ? P.green : P.sub, fontWeight: tf === t_ ? 700 : 400,
            }}>{TF_LABEL[t_]}</button>
          ))}
        </div>
        <button onClick={resetChart} title="Reset chart to default view" style={{ padding: '4px 9px', borderRadius: 4, fontSize: 10, cursor: 'pointer', border: `1px solid ${P.border}`, background: 'transparent', color: P.dim, marginLeft: 4 }}>
          Reset
        </button>
        <button
          onClick={takeSnapshot}
          disabled={!symbol}
          title="Save chart as PNG"
          style={{
            padding: '4px 9px', borderRadius: 4, fontSize: 10, cursor: symbol ? 'pointer' : 'not-allowed',
            border: `1px solid ${snapFlash ? P.green : P.border}`,
            background: snapFlash ? P.green + '22' : 'transparent',
            color: snapFlash ? P.green : P.dim, fontWeight: snapFlash ? 700 : 400,
          }}
        >
          {snapFlash ? 'Saved!' : 'Snapshot'}
        </button>
        {mode === 'rsi_futures' && (
          <span style={{ fontSize: 10, color: P.dim, marginLeft: 4 }}>
            RSI(14) + SMA(14) · Futures continuous (ratio back-adjusted)
          </span>
        )}
        {showFullChart && symbol && (
          <button
            onClick={() => onFullChart?.(tf)}
            title="Open full-page chart"
            style={{
              marginLeft: 'auto', padding: '4px 10px', borderRadius: 4, fontSize: 10, cursor: 'pointer',
              border: `1px solid ${P.blue}`, background: P.blue + '18', color: P.blue,
              fontWeight: 600, letterSpacing: '0.04em',
            }}
          >
            [+] Full Chart
          </button>
        )}
      </div>

      {/* Chart canvas */}
      <ChartBoundary>
        <div style={{ position: 'relative', height, background: P.bg }}>
          {chartErr && (
            <div style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 8, zIndex: 20 }}>
              <span style={{ color: P.red, fontWeight: 700 }}>Chart Error</span>
              <span style={{ color: P.sub, fontSize: 11 }}>{chartErr}</span>
              <button onClick={() => { setChartErr(null); window.location.reload() }} style={{ padding: '4px 14px', border: `1px solid ${P.red}`, background: 'transparent', color: P.red, cursor: 'pointer', borderRadius: 4, fontSize: 10 }}>Reload</button>
            </div>
          )}
          {!chartErr && isLoading && (
            <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', color: P.sub, fontSize: 12, zIndex: 10 }}>
              Loading {symbol} ({tf})...
            </div>
          )}
          {!chartErr && isError && (
            <div style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 6, zIndex: 10 }}>
              <span style={{ color: P.red, fontSize: 12 }}>No chart data for {symbol} ({tf})</span>
              <span style={{ color: P.sub, fontSize: 10 }}>
                {INTRADAY.has(tf) ? 'Intraday may be unavailable for this symbol' : errorMessage ?? ''}
              </span>
            </div>
          )}
          <div ref={chartDiv} style={{ width: '100%', height: '100%' }} />
        </div>
      </ChartBoundary>

      {/* OHLCV footer - hovered candle or latest bar */}
      {shown && (() => {
        const b = shown
        return (
          <div style={{ display: 'flex', gap: 20, padding: '7px 14px', fontSize: 10, color: P.sub, background: P.cell, borderTop: `1px solid ${P.border}`, fontFamily: 'monospace', fontVariantNumeric: 'tabular-nums', flexWrap: 'wrap', alignItems: 'center' }}>
            {hoverBar && <span style={{ color: P.blue, fontWeight: 700 }}>{fmtOhlcTime(hoverBar.time as string | number)}</span>}
            <span>O <span style={{ color: P.text }}>{b.open.toFixed(2)}</span></span>
            <span>H <span style={{ color: P.green }}>{b.high.toFixed(2)}</span></span>
            <span>L <span style={{ color: P.red }}>{b.low.toFixed(2)}</span></span>
            <span>C <span style={{ color: P.text }}>{b.close.toFixed(2)}</span></span>
            <span>Vol <span style={{ color: P.text }}>{((b.volume ?? 0) / 1e6).toFixed(2)}M</span></span>
            {rsiEnabled && (
              <>
                <span>RSI <span style={{ color: P.purple, fontWeight: 700 }}>{b.rsi != null ? b.rsi.toFixed(2) : '—'}</span></span>
                <span>MA <span style={{ color: P.amber, fontWeight: 700 }}>{b.rsi_ma != null ? b.rsi_ma.toFixed(2) : '—'}</span></span>
              </>
            )}
            {ohlcv && (
              <span style={{ marginLeft: 'auto', color: P.dim }}>
                {ohlcv.source && (
                  <span title={ohlcv.fallback_reason ? `fallback: ${ohlcv.fallback_reason}` : undefined}>
                    {ohlcv.source === 'broker_mcp'
                      ? (ohlcv.provider_label || 'Broker MCP')
                      : 'yfinance fallback'}{' | '}
                  </span>
                )}
                {ohlcv.count} bars | {fmtOhlcTime(ohlcv.from)} - {fmtOhlcTime(ohlcv.to)}
              </span>
            )}
          </div>
        )
      })()}
    </div>
  )
}
