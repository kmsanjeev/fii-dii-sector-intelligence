/**
 * Market Heat Map — evidence-first, EOD only, horizontal side-by-side comparison.
 *
 * Left = current window, Right = prior equal-length window, identical tile layout,
 * tile sizes and shared colour scale. Every tile opens stock-level evidence.
 * Checkpoints collapse to a one-line summary; FAIL blocks the affected map.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'

type PeriodCode = '1D' | '1W' | '1M'
type MapTab = 'stocks' | 'sectors' | 'nifty50'
type StockBasis = 'return' | 'delta'
type SectorMetric = 'price' | 'turnover' | 'cmf'
type Side = 'current' | 'prior'

type Checkpoint = { id: string; status: 'PASS' | 'WARN' | 'FAIL' | string; message: string; details?: Record<string, unknown> }
type PeriodWindow = { start: string; end: string }
type WindowBlock = { label: string; sessions: number; current_window: PeriodWindow; prior_window: PeriodWindow }
type BenchmarkReturn = { current_pct: number | null; prior_pct: number | null; delta_pp: number | null }

type Overview = {
  schema_version: string
  as_of: string
  generated_at_utc: string
  default_period: PeriodCode
  periods: { code: PeriodCode; sessions: number; label: string }[]
  calendar: { source: string; window_sessions: number; windows: Record<PeriodCode, WindowBlock> }
  benchmark: { name: string; close: number | null; source: string; as_of: string; returns: Record<PeriodCode, BenchmarkReturn> }
  classification: { source: string; mapped_symbols: number; others_symbols: number; etf_excluded: number; others_label: string }
  checkpoints: Checkpoint[]
}

type StockTile = {
  symbol: string
  name: string
  sector: string
  sector_label: string
  is_unclassified: boolean
  return_pct: number | null
  prior_return_pct: number | null
  delta_pp: number | null
  tv20_cr: number | null
  cmf_cur: number | null
  cmf_prior: number | null
  cmf_delta_pp: number | null
  flags: string[]
  impact_contribution_pp?: number | null
  weight_proxy_pct?: number
}

type StocksResponse = {
  as_of: string; period: PeriodCode; window: WindowBlock; tiles: StockTile[]
  universe: number; liquidity_top_n: number; top_liquid: string[]
}

type SectorTile = {
  sector: string; label: string; is_unclassified: boolean
  return_pct: number | null; prior_return_pct: number | null; delta_pp: number | null
  relative_return_pct: number | null; prior_relative_return_pct: number | null
  turnover_cr: number | null; turnover_share_pct: number | null; prior_turnover_share_pct: number | null
  turnover_share_delta_pp: number | null; cmf_cur: number | null; cmf_prior: number | null; cmf_delta_pp: number | null
  constituents: number
}

type SectorsResponse = {
  as_of: string; period: PeriodCode; window: WindowBlock; tiles: SectorTile[]
  market_turnover_cr: number | null; market_turnover_prior_cr: number | null
}

type EvidenceRow = {
  symbol: string; name: string; sector: string
  return_pct: number | null; prior_return_pct: number | null; delta_pp: number | null
  return_contribution_pp: number | null; prior_return_contribution_pp: number | null
  tv20_cr: number | null; tv_cr: number | null
  turnover_share_pct: number | null; turnover_share_delta_pp: number | null
  cmf_cur: number | null; cmf_prior: number | null; cmf_delta_pp: number | null; cmf_contribution_pp: number | null
  flags: string[]
}

type SectorEvidence = {
  as_of: string; period: PeriodCode; sector: string; tile: SectorTile | null
  metric_definitions: Record<string, string>; rows: EvidenceRow[]
}

type NiftyResponse = {
  as_of: string; period: PeriodCode; window: WindowBlock
  index: { name: string; close: number | null; return_pct: number | null; prior_return_pct: number | null; delta_pp: number | null; source: string; contribution_note: string }
  tiles: StockTile[]; constituents_source: string; universe: number
}

// ── Formatting / colour ──────────────────────────────────────────────────────

const fmt = (v: number | null | undefined, digits = 2, suffix = '') =>
  v === null || v === undefined || Number.isNaN(v) ? 'n/a' : `${v >= 0 ? '+' : ''}${v.toFixed(digits)}${suffix}`
const fmtPct = (v: number | null | undefined) => fmt(v, 2, '%')
const fmtPp = (v: number | null | undefined) => fmt(v, 2, 'pp')
const fmtCr = (v: number | null | undefined) => (v === null || v === undefined ? 'n/a' : `₹${Math.round(v).toLocaleString('en-IN')} cr`)
const fmtNum = (v: number | null | undefined, digits = 2) => (v === null || v === undefined || Number.isNaN(v) ? 'n/a' : v.toFixed(digits))

function hexToRgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '')
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)]
}
function mix(a: string, b: string, t: number): string {
  const [r1, g1, b1] = hexToRgb(a); const [r2, g2, b2] = hexToRgb(b)
  const c = (x: number, y: number) => Math.round(x + (y - x) * Math.max(0, Math.min(1, t)))
  return `rgb(${c(r1, r2)}, ${c(g1, g2)}, ${c(b1, b2)})`
}
const NEUTRAL = '#232a3a'
function heatColor(value: number | null | undefined, maxAbs: number, center = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '#1b2130'
  if (maxAbs <= 0) return NEUTRAL
  const t = Math.min(1, Math.abs(value - center) / maxAbs)
  return value >= center ? mix(NEUTRAL, '#15803d', 0.25 + 0.75 * t) : mix(NEUTRAL, '#b91c1c', 0.25 + 0.75 * t)
}
function scaleMax(values: (number | null | undefined)[], floor: number): number {
  const xs = values.filter((v): v is number => v !== null && v !== undefined && Number.isFinite(v)).map(Math.abs).sort((a, b) => a - b)
  if (!xs.length) return floor
  return Math.max(floor, xs[Math.min(xs.length - 1, Math.floor(xs.length * 0.9))])
}
const avg = (values: (number | null | undefined)[], fallback = 0) => {
  const xs = values.filter((v): v is number => v !== null && v !== undefined && Number.isFinite(v))
  return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : fallback
}

// ── Treemap layout (balanced binary split; identical for both panels) ───────

type Rect = { x: number; y: number; w: number; h: number }
type LayoutItem<T> = { item: T; weight: number }
function splitLayout<T>(entries: LayoutItem<T>[], rect: Rect): { item: T; rect: Rect }[] {
  if (!entries.length) return []
  if (entries.length === 1) return [{ item: entries[0].item, rect }]
  const total = entries.reduce((s, e) => s + Math.max(0, e.weight), 0)
  if (total <= 0) {
    const wEach = rect.w / entries.length
    return entries.map((e, i) => ({ item: e.item, rect: { x: rect.x + i * wEach, y: rect.y, w: wEach, h: rect.h } }))
  }
  let acc = 0; let cut = 1
  for (let i = 0; i < entries.length - 1; i++) {
    acc += Math.max(0, entries[i].weight)
    if (acc >= total / 2) { cut = i + 1; break }
  }
  const left = entries.slice(0, cut); const right = entries.slice(cut)
  const leftW = left.reduce((s, e) => s + Math.max(0, e.weight), 0)
  const frac = total > 0 ? leftW / total : left.length / entries.length
  if (rect.w >= rect.h) {
    const w1 = rect.w * frac
    return [
      ...splitLayout(left, { x: rect.x, y: rect.y, w: w1, h: rect.h }),
      ...splitLayout(right, { x: rect.x + w1, y: rect.y, w: rect.w - w1, h: rect.h }),
    ]
  }
  const h1 = rect.h * frac
  return [
    ...splitLayout(left, { x: rect.x, y: rect.y, w: rect.w, h: h1 }),
    ...splitLayout(right, { x: rect.x, y: rect.y + h1, w: rect.w, h: rect.h - h1 }),
  ]
}

type TipRow = [string, string]
type TipData = { title: string; sub?: string; rows: TipRow[]; footer?: string }
type TileSpec = {
  key: string; label: string; sub: string; weight: number; color: string
  onClick: () => void; testId: string; tip: TipData
}
type GroupSpec = { key: string; label: string; sub: string; items: TileSpec[]; onClick?: () => void }

const THEME_FONT = "ui-monospace, 'Cascadia Code', 'Fira Code', Consolas, monospace"

function Treemap({ groups, height = 560 }: { groups: GroupSpec[]; height?: number }) {
  const wrapRef = useRef<HTMLDivElement>(null)
  // Lay out in real CSS pixels (1 SVG unit = 1px) so both side-by-side maps fill
  // their panel at any width without viewBox letterboxing or stretched text.
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const measure = () => setWidth(Math.max(240, Math.floor(el.clientWidth)))
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const W = width || 640
  const H = Math.max(320, height)
  const [tip, setTip] = useState<{ x: number; y: number; data: TipData } | null>(null)
  const groupEntries: LayoutItem<GroupSpec>[] = groups.map(g => ({ item: g, weight: g.items.reduce((s, it) => s + Math.max(0, it.weight), 0) }))
  const groupRects = splitLayout(groupEntries, { x: 0, y: 0, w: W, h: H })

  const moveTip = (e: React.MouseEvent, data: TipData) => {
    const bounds = wrapRef.current?.getBoundingClientRect()
    if (!bounds) return
    const tw = 238; const th = 150
    let x = e.clientX - bounds.left + 14
    let y = e.clientY - bounds.top + 14
    if (x + tw > bounds.width - 6) x = e.clientX - bounds.left - tw - 12
    if (y + th > bounds.height - 6) y = e.clientY - bounds.top - th - 12
    setTip({ x: Math.max(6, x), y: Math.max(6, y), data })
  }

  return (
    <div ref={wrapRef} style={{ position: 'relative', fontFamily: THEME_FONT }} onMouseLeave={() => setTip(null)}>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H} preserveAspectRatio="none" role="img" aria-label="Market heat map treemap"
        style={{ display: 'block', background: '#0D121B', borderRadius: 5, fontFamily: THEME_FONT }}>
        {groupRects.map(({ item: g, rect: gr }) => {
          const headerH = Math.min(20, Math.max(0, gr.h * 0.16))
          const innerRect = { x: gr.x + 1.5, y: gr.y + headerH + 1.5, w: Math.max(0, gr.w - 3), h: Math.max(0, gr.h - headerH - 3) }
          const itemRects = splitLayout(g.items.map(it => ({ item: it, weight: Math.max(0, it.weight) })), innerRect)
          const showGroupLabel = gr.w > 66 && headerH > 9
          return (
            <g key={g.key}>
              <rect x={gr.x + 0.5} y={gr.y + 0.5} width={Math.max(0, gr.w - 1)} height={Math.max(0, gr.h - 1)} fill="#0F1622" stroke="rgba(42,50,69,0.55)" strokeWidth={0.75} rx={2} />
              {showGroupLabel && (
                <text x={gr.x + 6} y={gr.y + headerH - 4} fill="#9AA8BA" fontSize={9} fontWeight={700} letterSpacing={0.2}
                  style={{ cursor: g.onClick ? 'pointer' : 'default', fontFamily: THEME_FONT }} onClick={g.onClick} data-testid={`heat-group-${g.key}`}>
                  {g.label} <tspan fill="#64748B" fontWeight={400}>{g.sub}</tspan>
                </text>
              )}
              {itemRects.map(({ item: it, rect: r }) => {
                const showLabel = r.w > 44 && r.h > 24
                const showSub = r.w > 62 && r.h > 39
                return (
                  <g key={it.key} onClick={it.onClick} onMouseMove={e => moveTip(e, it.tip)} style={{ cursor: 'pointer' }} data-testid={it.testId}>
                    <rect x={r.x + 0.5} y={r.y + 0.5} width={Math.max(0, r.w - 1)} height={Math.max(0, r.h - 1)} rx={1.5}
                      fill={it.color} stroke="rgba(10,13,20,0.35)" strokeWidth={0.5} />
                    {showLabel && (
                      <text x={r.x + 5} y={r.y + 16} fill="#F1F5F9" fontSize={Math.min(12, Math.max(8.5, r.h * 0.2))} fontWeight={800} pointerEvents="none" style={{ fontFamily: THEME_FONT }}>{it.label}</text>
                    )}
                    {showSub && (
                      <text x={r.x + 5} y={r.y + 29} fill="#E2E8F0" fontSize={8.5} pointerEvents="none" style={{ fontFamily: THEME_FONT }}>{it.sub}</text>
                    )}
                  </g>
                )
              })}
            </g>
          )
        })}
      </svg>
      {tip && (
        <div data-testid="heat-tooltip" style={{
          position: 'absolute', left: tip.x, top: tip.y, width: 238, zIndex: 20, pointerEvents: 'none',
          background: '#0E1523', border: '1px solid #334155', borderRadius: 6, padding: '8px 9px',
          boxShadow: '0 12px 28px rgba(0,0,0,.55)', color: '#CBD5E1', fontFamily: THEME_FONT, fontSize: 9.5, lineHeight: 1.5,
          transition: 'left 70ms linear, top 70ms linear, opacity 100ms ease',
        }}>
          <div style={{ color: '#F8FAFC', fontWeight: 800, fontSize: 10.5 }}>{tip.data.title}</div>
          {tip.data.sub && <div style={{ color: '#64748B', fontSize: 8.5, marginBottom: 4 }}>{tip.data.sub}</div>}
          {tip.data.rows.map(([k, v], i) => (
            <div key={`${k}-${i}`} style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
              <span style={{ color: '#64748B' }}>{k}</span><span style={{ color: '#E2E8F0', fontWeight: 700 }}>{v}</span>
            </div>
          ))}
          {tip.data.footer && <div style={{ color: '#60A5FA', marginTop: 4, fontSize: 8.5 }}>{tip.data.footer}</div>}
        </div>
      )}
    </div>
  )
}

// ── Shared small UI ──────────────────────────────────────────────────────────

const btn = (active: boolean, color = '#3b82f6'): React.CSSProperties => ({
  padding: '3px 8px', borderRadius: 4, fontSize: 9.5, fontFamily: 'inherit', cursor: 'pointer',
  border: `1px solid ${active ? color : '#263043'}`, background: active ? `${color}22` : 'transparent',
  color: active ? color : '#94a3b8', fontWeight: active ? 700 : 500, whiteSpace: 'nowrap',
})
const panel: React.CSSProperties = { background: '#10141E', border: '1px solid #1E2332', borderRadius: 7 }
const labelStyle: React.CSSProperties = { color: '#64748B', fontSize: 8.5, letterSpacing: 0.9, textTransform: 'uppercase', fontWeight: 700 }

// ── Evidence Drawers ─────────────────────────────────────────────────────────

function StockEvidence({ tile, period, onClose, onBack }: { tile: StockTile; period: PeriodCode; onClose: () => void; onBack?: () => void }) {
  const facts: [string, string][] = [
    ['Sector', tile.is_unclassified ? 'Others (unclassified)' : tile.sector_label],
    [`${period} return`, fmtPct(tile.return_pct)],
    ['Prior window return', fmtPct(tile.prior_return_pct)],
    ['Δ vs prior', fmtPp(tile.delta_pp)],
    ['20D avg traded value', fmtCr(tile.tv20_cr)],
    ['CMF (price-volume proxy)', `${fmtNum(tile.cmf_cur, 3)} vs ${fmtNum(tile.cmf_prior, 3)} prior`],
    ['CMF Δ', fmtPp(tile.cmf_delta_pp)],
    ...(tile.impact_contribution_pp !== undefined ? [['NIFTY 50 impact proxy', fmtPp(tile.impact_contribution_pp)] as [string, string]] : []),
    ...(tile.weight_proxy_pct !== undefined ? [['Traded-value weight proxy', `${fmtNum(tile.weight_proxy_pct, 2)}%`] as [string, string]] : []),
  ]
  return (
    <div data-testid="heat-drawer">
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
        {onBack && <button onClick={onBack} style={btn(false)}>← Back</button>}
        <div style={{ flex: 1 }}>
          <div style={{ fontSize: 14, fontWeight: 800, color: '#f1f5f9' }}>{tile.symbol}</div>
          <div style={{ fontSize: 10.5, color: '#94a3b8' }}>{tile.name}</div>
        </div>
        <button onClick={onClose} style={btn(false)}>Close</button>
      </div>
      <table className="cf-table" style={{ width: '100%', fontSize: 10.5 }}>
        <tbody>
          {facts.map(([k, v]) => <tr key={k}><td style={{ color: '#64748b', padding: '3px 6px', width: '45%' }}>{k}</td><td style={{ color: '#e2e8f0', padding: '3px 6px', fontWeight: 600 }}>{v}</td></tr>)}
        </tbody>
      </table>
      {tile.flags.length > 0 && (
        <div style={{ marginTop: 8, display: 'flex', gap: 4, flexWrap: 'wrap' }}>
          {tile.flags.map(f => <span key={f} style={{ fontSize: 9.5, padding: '2px 6px', borderRadius: 4, background: '#f59e0b18', color: '#f59e0b', border: '1px solid #f59e0b44' }}>{f.replace(/_/g, ' ')}</span>)}
        </div>
      )}
      <div style={{ marginTop: 9, fontSize: 9.5, color: '#64748b', lineHeight: 1.5 }}>
        Adjusted NSE history · traded value = close × volume. Missing endpoints show n/a and are never bridged across relisting gaps.
        {tile.flags.includes('n/a_prior') && ' Prior window unavailable (insufficient NSE sessions).'}
      </div>
      <div style={{ marginTop: 9 }}>
        <Link to={`/stocks/${encodeURIComponent(tile.symbol)}`} style={{ color: '#60a5fa', fontSize: 10.5 }}>Open stock page →</Link>
      </div>
    </div>
  )
}

function SectorEvidenceDrawer({ sector, period, metric, onClose }: { sector: string; period: PeriodCode; metric: SectorMetric; onClose: () => void }) {
  const [stock, setStock] = useState<StockTile | null>(null)
  const q = useQuery<SectorEvidence>({
    queryKey: ['heatmap', 'sector-evidence', sector, period],
    queryFn: () => api.get<SectorEvidence>('/heatmap/sectors/evidence', { params: { sector, period } }).then(r => r.data),
  })
  const rows = useMemo(() => {
    const rs = [...(q.data?.rows ?? [])]
    const key = metric === 'price' ? 'return_contribution_pp' : metric === 'turnover' ? 'turnover_share_delta_pp' : 'cmf_contribution_pp'
    rs.sort((a, b) => ((b[key] as number | null) ?? -1e9) - ((a[key] as number | null) ?? -1e9))
    return rs
  }, [q.data, metric])
  if (stock) return <StockEvidence tile={stock} period={period} onClose={onClose} onBack={() => setStock(null)} />
  if (q.isLoading) return <div data-testid="heat-drawer" style={{ color: '#94a3b8', fontSize: 11 }}>Loading contributing stocks…</div>
  if (q.isError || !q.data) return <div data-testid="heat-drawer" style={{ color: '#f87171', fontSize: 11 }}>Evidence unavailable for {sector}.</div>
  const tile = q.data.tile
  const metricLabel = metric === 'price' ? 'Price return' : metric === 'turnover' ? 'Turnover-share Δ' : 'Directional turnover / CMF Δ'
  const contribKey = metric === 'price' ? 'return_contribution_pp' : metric === 'turnover' ? 'turnover_share_delta_pp' : 'cmf_contribution_pp'
  const contribLabel = metric === 'price' ? 'Contribution (pp)' : metric === 'turnover' ? 'Share Δ (pp)' : 'CMF Δ (pp)'
  return (
    <div data-testid="heat-drawer">
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
        <div style={{ flex: 1 }}>
          <div style={{ fontSize: 14, fontWeight: 800, color: '#f1f5f9' }}>{tile?.label ?? sector}</div>
          <div style={{ fontSize: 9.5, color: '#64748b' }}>{period} · {tile?.constituents ?? rows.length} constituents · {rows.length} with evidence</div>
        </div>
        <button onClick={onClose} style={btn(false)}>Close</button>
      </div>
      {tile && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 5, marginBottom: 7, fontSize: 10 }}>
          <div style={{ ...panel, padding: '5px 7px' }}><span style={{ color: '#64748b' }}>Return </span><b style={{ color: '#f1f5f9' }}>{fmtPct(tile.return_pct)}</b><span style={{ color: '#64748b' }}> · prior {fmtPct(tile.prior_return_pct)}</span></div>
          <div style={{ ...panel, padding: '5px 7px' }}><span style={{ color: '#64748b' }}>Turnover share </span><b style={{ color: '#f1f5f9' }}>{fmtNum(tile.turnover_share_pct, 2)}%</b><span style={{ color: '#64748b' }}> · Δ {fmtPp(tile.turnover_share_delta_pp)}</span></div>
          <div style={{ ...panel, padding: '5px 7px' }}><span style={{ color: '#64748b' }}>CMF </span><b style={{ color: '#f1f5f9' }}>{fmtNum(tile.cmf_cur, 3)}</b><span style={{ color: '#64748b' }}> · prior {fmtNum(tile.cmf_prior, 3)}</span></div>
          <div style={{ ...panel, padding: '5px 7px' }}><span style={{ color: '#64748b' }}>Turnover </span><b style={{ color: '#f1f5f9' }}>{fmtCr(tile.turnover_cr)}</b></div>
        </div>
      )}
      <div style={{ fontSize: 9.5, color: '#94a3b8', marginBottom: 5 }}>
        Ranked by <b>{metricLabel}</b> contribution. {q.data.metric_definitions[metric] ?? ''}
        {metric === 'cmf' && ' Price-volume proxy only — not institutional/FII flow.'}
      </div>
      <div style={{ maxHeight: 420, overflowY: 'auto', border: '1px solid #1e2332', borderRadius: 4 }}>
        <table className="cf-table" style={{ width: '100%', fontSize: 10 }}>
          <thead><tr><th style={{ textAlign: 'left' }}>Stock</th><th>{contribLabel}</th><th>Return</th><th>Prior</th><th>TV20</th></tr></thead>
          <tbody>
            {rows.map(r => (
              <tr key={r.symbol} data-testid={`evidence-row-${r.symbol}`} style={{ cursor: 'pointer' }}
                onClick={() => setStock({
                  symbol: r.symbol, name: r.name, sector: r.sector, sector_label: r.sector.replace(/_/g, ' '),
                  is_unclassified: r.sector === 'OTHER', return_pct: r.return_pct, prior_return_pct: r.prior_return_pct,
                  delta_pp: r.delta_pp, tv20_cr: r.tv20_cr, cmf_cur: r.cmf_cur, cmf_prior: r.cmf_prior,
                  cmf_delta_pp: r.cmf_delta_pp, flags: r.flags,
                })}>
                <td style={{ textAlign: 'left' }}><b style={{ color: '#e2e8f0' }}>{r.symbol}</b><div style={{ color: '#64748b', fontSize: 9 }}>{r.name}</div></td>
                <td style={{ color: (((r as Record<string, unknown>)[contribKey] as number | null) ?? 0) >= 0 ? '#4ade80' : '#f87171', fontWeight: 700 }}>{fmtPp((r as Record<string, unknown>)[contribKey] as number | null)}</td>
                <td>{fmtPct(r.return_pct)}</td><td>{fmtPct(r.prior_return_pct)}</td>
                <td>{r.tv20_cr === null ? 'n/a' : `₹${Math.round(r.tv20_cr)} cr`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div style={{ marginTop: 7, fontSize: 9.5, color: '#64748b' }}>
        Sum of contributions reconciles to the sector tile. Click any stock for its evidence card.
        {tile && <Link to={`/sectors/${encodeURIComponent(tile.sector)}`} style={{ color: '#60a5fa', marginLeft: 8 }}>Open sector page →</Link>}
      </div>
    </div>
  )
}

function NiftyIndexDrawer({ period, onClose }: { period: PeriodCode; onClose: () => void }) {
  const q = useQuery<NiftyResponse>({
    queryKey: ['heatmap', 'nifty50', period],
    queryFn: () => api.get<NiftyResponse>('/heatmap/nifty50', { params: { period } }).then(r => r.data),
  })
  const [stock, setStock] = useState<StockTile | null>(null)
  if (stock) return <StockEvidence tile={stock} period={period} onClose={onClose} onBack={() => setStock(null)} />
  if (q.isLoading) return <div data-testid="heat-drawer" style={{ color: '#94a3b8', fontSize: 11 }}>Loading NIFTY 50 contributors…</div>
  if (q.isError || !q.data) return <div data-testid="heat-drawer" style={{ color: '#f87171', fontSize: 11 }}>NIFTY 50 evidence unavailable.</div>
  const { index, tiles } = q.data
  return (
    <div data-testid="heat-drawer">
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
        <div style={{ flex: 1 }}>
          <div style={{ fontSize: 14, fontWeight: 800, color: '#f1f5f9' }}>{index.name} contributors</div>
          <div style={{ fontSize: 9.5, color: '#64748b' }}>{period} · index {fmtPct(index.return_pct)} · prior {fmtPct(index.prior_return_pct)} · Δ {fmtPp(index.delta_pp)} · source {index.source}</div>
        </div>
        <button onClick={onClose} style={btn(false)}>Close</button>
      </div>
      <div style={{ fontSize: 9.5, color: '#94a3b8', marginBottom: 5 }}>{index.contribution_note}</div>
      <div style={{ maxHeight: 440, overflowY: 'auto', border: '1px solid #1e2332', borderRadius: 4 }}>
        <table className="cf-table" style={{ width: '100%', fontSize: 10 }}>
          <thead><tr><th style={{ textAlign: 'left' }}>Constituent</th><th>Impact proxy (pp)</th><th>Return</th><th>Prior</th><th>Weight proxy</th></tr></thead>
          <tbody>
            {tiles.map(t => (
              <tr key={t.symbol} data-testid={`nifty-row-${t.symbol}`} style={{ cursor: 'pointer' }} onClick={() => setStock(t)}>
                <td style={{ textAlign: 'left' }}><b style={{ color: '#e2e8f0' }}>{t.symbol}</b></td>
                <td style={{ color: (t.impact_contribution_pp ?? 0) >= 0 ? '#4ade80' : '#f87171', fontWeight: 700 }}>{fmtPp(t.impact_contribution_pp)}</td>
                <td>{fmtPct(t.return_pct)}</td><td>{fmtPct(t.prior_return_pct)}</td>
                <td>{fmtNum(t.weight_proxy_pct, 2)}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ── Page ─────────────────────────────────────────────────────────────────────

export function HeatMapPage() {
  const [tab, setTab] = useState<MapTab>('stocks')
  const [period, setPeriod] = useState<PeriodCode | null>(null)
  const [stockBasis, setStockBasis] = useState<StockBasis>('return')
  const [sectorMetric, setSectorMetric] = useState<SectorMetric>('price')
  const [universe, setUniverse] = useState<'top500' | 'all'>('top500')
  const [search, setSearch] = useState('')
  const [selectedSector, setSelectedSector] = useState<string | null>(null)
  const [selectedStock, setSelectedStock] = useState<StockTile | null>(null)
  const [niftyIndexOpen, setNiftyIndexOpen] = useState(false)
  const [showWarnings, setShowWarnings] = useState(false)

  const overviewQ = useQuery<Overview>({
    queryKey: ['heatmap', 'overview'],
    queryFn: () => api.get<Overview>('/heatmap/overview').then(r => r.data),
  })
  const activePeriod: PeriodCode = period ?? overviewQ.data?.default_period ?? '1W'

  const stocksQ = useQuery<StocksResponse>({
    queryKey: ['heatmap', 'stocks', activePeriod],
    queryFn: () => api.get<StocksResponse>('/heatmap/stocks', { params: { period: activePeriod } }).then(r => r.data),
    enabled: !!overviewQ.data && tab === 'stocks',
  })
  const sectorsQ = useQuery<SectorsResponse>({
    queryKey: ['heatmap', 'sectors', activePeriod],
    queryFn: () => api.get<SectorsResponse>('/heatmap/sectors', { params: { period: activePeriod } }).then(r => r.data),
    enabled: !!overviewQ.data && tab === 'sectors',
  })
  const niftyQ = useQuery<NiftyResponse>({
    queryKey: ['heatmap', 'nifty50', activePeriod],
    queryFn: () => api.get<NiftyResponse>('/heatmap/nifty50', { params: { period: activePeriod } }).then(r => r.data),
    enabled: !!overviewQ.data && tab === 'nifty50',
  })

  const overview = overviewQ.data
  const windowInfo = overview?.calendar.windows[activePeriod]
  const bench = overview?.benchmark.returns[activePeriod]
  const checkpoints = overview?.checkpoints ?? []
  const passCount = checkpoints.filter(c => c.status === 'PASS').length
  const warnChecks = checkpoints.filter(c => c.status === 'WARN')
  const failChecks = checkpoints.filter(c => c.status === 'FAIL')

  const blocking = useMemo(() => {
    if (!overview) return null
    const ids = tab === 'sectors' ? ['contribution_reconciliation', 'calendar_alignment']
      : tab === 'nifty50' ? ['nifty50_constituents', 'calendar_alignment']
        : ['calendar_alignment']
    return (overview.checkpoints ?? []).find(c => c.status === 'FAIL' && ids.includes(c.id)) ?? null
  }, [overview, tab])

  const openStock = (t: StockTile) => { setSelectedSector(null); setNiftyIndexOpen(false); setSelectedStock(t) }

  // Build identical-layout groups for both sides (current & prior).
  const { currentGroups, priorGroups, legend } = useMemo(() => {
    const q = search.trim().toUpperCase()
    if (tab === 'stocks' && stocksQ.data) {
      const topSet = new Set(stocksQ.data.top_liquid)
      let tiles = stocksQ.data.tiles.filter(t => universe === 'all' || topSet.has(t.symbol))
      if (q) tiles = tiles.filter(t => t.symbol.includes(q) || t.name.toUpperCase().includes(q))
      const curVals = tiles.map(t => stockBasis === 'delta' ? t.delta_pp : t.return_pct)
      const priorVals = tiles.map(t => stockBasis === 'delta' ? t.delta_pp : t.prior_return_pct)
      const maxAbs = scaleMax([...curVals, ...priorVals], stockBasis === 'delta' ? 5 : (activePeriod === '1D' ? 3 : activePeriod === '1W' ? 8 : 18))
      const build = (side: Side): GroupSpec[] => {
        const bySector = new Map<string, StockTile[]>()
        for (const t of tiles) {
          const key = t.is_unclassified ? 'OTHER' : t.sector
          if (!bySector.has(key)) bySector.set(key, [])
          bySector.get(key)!.push(t)
        }
        return [...bySector.entries()]
          .sort((a, b) => b[1].reduce((s, t) => s + (t.tv20_cr ?? 0), 0) - a[1].reduce((s, t) => s + (t.tv20_cr ?? 0), 0))
          .map(([sec, list]) => ({
            key: sec, label: list[0].sector_label, sub: `${list.length} stocks`,
            items: list.map(t => {
              const primary = stockBasis === 'delta' ? t.delta_pp : (side === 'current' ? t.return_pct : t.prior_return_pct)
              const sub = stockBasis === 'delta'
                ? `Δ ${fmtPp(t.delta_pp)}`
                : side === 'current' ? `${fmtPct(t.return_pct)}${t.delta_pp !== null ? ` · Δ ${fmtPp(t.delta_pp)}` : ''}` : fmtPct(t.prior_return_pct)
              return {
                key: `${side}-${t.symbol}`, label: t.symbol, sub,
                weight: Math.max(0.01, t.tv20_cr ?? 0.01), color: heatColor(primary, maxAbs),
                testId: side === 'current' ? `heat-stock-${t.symbol}` : `heat-prior-stock-${t.symbol}`,
                onClick: () => openStock(t),
                tip: {
                  title: t.symbol, sub: `${t.is_unclassified ? 'Others (unclassified)' : t.sector_label} · ${side === 'current' ? 'Current' : 'Prior'} ${activePeriod}`,
                  rows: [
                    [`Current ${activePeriod}`, fmtPct(t.return_pct)],
                    [`Prior ${activePeriod}`, fmtPct(t.prior_return_pct)],
                    ['Δ change', fmtPp(t.delta_pp)],
                    ['20D avg traded value', fmtCr(t.tv20_cr)],
                  ],
                  footer: 'Click for contributing-stock evidence →',
                },
              }
            }),
          }))
      }
      return { currentGroups: build('current'), priorGroups: build('prior'), legend: { kind: 'return' as const, maxAbs } }
    }

    if (tab === 'sectors' && sectorsQ.data) {
      let tiles = sectorsQ.data.tiles
      if (q) tiles = tiles.filter(t => t.sector.includes(q) || t.label.toUpperCase().includes(q))
      const curVal = (t: SectorTile) => sectorMetric === 'price' ? t.return_pct : sectorMetric === 'turnover' ? t.turnover_share_pct : t.cmf_cur
      const priorVal = (t: SectorTile) => sectorMetric === 'price' ? t.prior_return_pct : sectorMetric === 'turnover' ? t.prior_turnover_share_pct : t.cmf_prior
      const allVals = [...tiles.map(curVal), ...tiles.map(priorVal)]
      const center = sectorMetric === 'turnover' ? avg(allVals) : 0
      const maxAbs = sectorMetric === 'price'
        ? scaleMax(allVals, activePeriod === '1D' ? 1.5 : activePeriod === '1W' ? 4 : 10)
        : sectorMetric === 'turnover' ? Math.max(0.5, scaleMax(allVals.map(v => (v ?? center) - center), 0.5)) : Math.max(0.1, scaleMax(allVals, 0.15))
      const build = (side: Side): GroupSpec[] => {
        const items: TileSpec[] = tiles.map(t => {
          const v = side === 'current' ? curVal(t) : priorVal(t)
          const sub = sectorMetric === 'price' ? `${fmtPct(v)} · Δ ${fmtPp(t.delta_pp)}`
            : sectorMetric === 'turnover' ? `${fmtNum(v, 2)}% · Δ ${fmtPp(t.turnover_share_delta_pp)}`
              : `${fmtNum(v, 3)} · Δ ${fmtPp(t.cmf_delta_pp)}`
          return {
            key: `${side}-${t.sector}`, label: t.label, sub,
            weight: Math.max(0.01, t.turnover_cr ?? (t.is_unclassified ? 0.5 : 1)),
            color: t.is_unclassified ? '#334155' : heatColor(v, maxAbs, center),
            testId: side === 'current' ? `heat-sector-${t.sector}` : `heat-prior-sector-${t.sector}`,
            onClick: () => { setSelectedStock(null); setNiftyIndexOpen(false); setSelectedSector(t.sector) },
            tip: {
              title: t.label, sub: `${side === 'current' ? 'Current' : 'Prior'} ${activePeriod} · ${t.constituents} constituents${t.is_unclassified ? ' · unclassified bucket' : ''}`,
              rows: [
                [`Current ${activePeriod} return`, fmtPct(t.return_pct)],
                [`Prior ${activePeriod} return`, fmtPct(t.prior_return_pct)],
                ['Δ return', fmtPp(t.delta_pp)],
                ['Turnover share', `${fmtNum(t.turnover_share_pct, 2)}% (Δ ${fmtPp(t.turnover_share_delta_pp)})`],
                ['CMF (proxy)', `${fmtNum(t.cmf_cur, 3)} vs ${fmtNum(t.cmf_prior, 3)}`],
              ],
              footer: 'Click for contributing stocks →',
            },
          }
        })
        return [{ key: 'sectors', label: 'SECTORS', sub: `${items.length} blocks · click any block for stocks`, items }]
      }
      return { currentGroups: build('current'), priorGroups: build('prior'), legend: { kind: sectorMetric === 'price' ? 'return' as const : 'other' as const, maxAbs } }
    }

    if (tab === 'nifty50' && niftyQ.data) {
      let tiles = niftyQ.data.tiles
      if (q) tiles = tiles.filter(t => t.symbol.includes(q) || t.name.toUpperCase().includes(q))
      const curVals = tiles.map(t => stockBasis === 'delta' ? t.delta_pp : t.return_pct)
      const priorVals = tiles.map(t => stockBasis === 'delta' ? t.delta_pp : t.prior_return_pct)
      const maxAbs = scaleMax([...curVals, ...priorVals], stockBasis === 'delta' ? 5 : (activePeriod === '1D' ? 2 : activePeriod === '1W' ? 6 : 15))
      const build = (side: Side): GroupSpec[] => ([{
        key: 'nifty50', label: 'NIFTY 50', sub: `${tiles.length} constituents · click index header for contributors`,
        onClick: () => { setSelectedStock(null); setSelectedSector(null); setNiftyIndexOpen(true) },
        items: tiles.map(t => {
          const primary = stockBasis === 'delta' ? t.delta_pp : (side === 'current' ? t.return_pct : t.prior_return_pct)
          const sub = stockBasis === 'delta' ? `Δ ${fmtPp(t.delta_pp)}` : side === 'current' ? `${fmtPct(t.return_pct)} · Δ ${fmtPp(t.delta_pp)}` : fmtPct(t.prior_return_pct)
          return {
            key: `${side}-${t.symbol}`, label: t.symbol, sub,
            weight: Math.max(0.01, t.tv20_cr ?? 0.01), color: heatColor(primary, maxAbs),
            testId: side === 'current' ? `heat-nifty-${t.symbol}` : `heat-prior-nifty-${t.symbol}`,
            onClick: () => openStock(t),
            tip: {
              title: t.symbol, sub: `NIFTY 50 constituent · ${side === 'current' ? 'Current' : 'Prior'} ${activePeriod}`,
              rows: [
                [`Current ${activePeriod}`, fmtPct(t.return_pct)],
                [`Prior ${activePeriod}`, fmtPct(t.prior_return_pct)],
                ['Δ change', fmtPp(t.delta_pp)],
                ['Impact proxy', fmtPp(t.impact_contribution_pp)],
                ['Weight proxy', `${fmtNum(t.weight_proxy_pct, 2)}%`],
              ],
              footer: 'Click for evidence →',
            },
          }
        }),
      }])
      return { currentGroups: build('current'), priorGroups: build('prior'), legend: { kind: 'return' as const, maxAbs } }
    }
    return { currentGroups: [] as GroupSpec[], priorGroups: [] as GroupSpec[], legend: { kind: 'return' as const, maxAbs: 1 } }
  }, [tab, stocksQ.data, sectorsQ.data, niftyQ.data, universe, search, stockBasis, sectorMetric, activePeriod])

  const activeQ = tab === 'stocks' ? stocksQ : tab === 'sectors' ? sectorsQ : niftyQ
  const drawerOpen = !!selectedStock || !!selectedSector || niftyIndexOpen
  const niftyIndex = niftyQ.data?.index

  return (
    <div data-testid="heatmap-page" style={{
      padding: '10px 14px', display: 'flex', flexDirection: 'column', gap: 7, minHeight: '100%',
      background: '#0A0D14', color: '#E2E8F0', fontFamily: THEME_FONT,
    }}>
      {/* Header */}
      <div style={{ ...panel, padding: '7px 10px', display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <div style={{ fontSize: 14, fontWeight: 800, letterSpacing: 2 }}>MARKET HEAT MAP</div>
        <div style={{ display: 'flex', gap: 3 }} data-testid="heatmap-tabs">
          {([['stocks', 'Stocks'], ['sectors', 'Sectors'], ['nifty50', 'NIFTY 50']] as [MapTab, string][]).map(([k, l]) => (
            <button key={k} data-testid={`tab-${k}`} onClick={() => { setTab(k); setSelectedSector(null); setSelectedStock(null); setNiftyIndexOpen(false) }} style={btn(tab === k)}>{l}</button>
          ))}
        </div>
        <div style={{ display: 'flex', gap: 3 }} data-testid="heatmap-periods">
          {(['1D', '1W', '1M'] as PeriodCode[]).map(p => (
            <button key={p} data-testid={`period-${p}`} onClick={() => setPeriod(p)} style={btn(activePeriod === p, '#22c55e')}>{p}</button>
          ))}
        </div>
        {overview && windowInfo && (
          <span style={{ fontSize: 9.5, color: '#94a3b8', whiteSpace: 'nowrap' }}>
            As of <b style={{ color: '#f1f5f9' }}>{overview.as_of}</b> (EOD) · Current {windowInfo.current_window.start} → {windowInfo.current_window.end} · Prior {windowInfo.prior_window.start} → {windowInfo.prior_window.end}
          </span>
        )}
        <span style={{ marginLeft: 'auto', display: 'flex', gap: 6, alignItems: 'center' }}>
          {overview && bench && (
            <span data-testid="nifty-benchmark" style={{ fontSize: 9.5, padding: '3px 7px', borderRadius: 4, background: '#0f1624', border: '1px solid #1e2a44', whiteSpace: 'nowrap' }}>
              <b style={{ color: '#93c5fd' }}>{overview.benchmark.name}</b> {activePeriod}{' '}
              <b style={{ color: (bench.current_pct ?? 0) >= 0 ? '#4ade80' : '#f87171' }}>{fmtPct(bench.current_pct)}</b>
              <span style={{ color: '#64748b' }}> · prior {fmtPct(bench.prior_pct)} · Δ {fmtPp(bench.delta_pp)} · src {overview.benchmark.source}</span>
            </span>
          )}
        </span>
      </div>

      {/* One-line checkpoint summary + controls */}
      <div style={{ ...panel, padding: '5px 9px', display: 'flex', flexDirection: 'column', gap: 5 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <button data-testid="checkpoint-summary" onClick={() => setShowWarnings(v => !v)} style={{
            border: '1px solid #1e2a3d', background: '#0d121b', borderRadius: 5, padding: '3px 8px',
            font: 'inherit', fontSize: 9, cursor: 'pointer', display: 'inline-flex', gap: 8, alignItems: 'center', color: '#94a3b8',
          }}>
            <span style={{ color: '#4ade80' }}>● Pass: {passCount}/{checkpoints.length}</span>
            <span style={{ color: warnChecks.length ? '#f59e0b' : '#4ade80' }}>● Warn: {warnChecks.length}/{checkpoints.length}</span>
            {failChecks.length > 0 && <span style={{ color: '#f87171' }}>● Fail: {failChecks.length}/{checkpoints.length}</span>}
            <span style={{ color: '#f59e0b' }}>&amp;&amp; Warnings ({warnChecks.length + failChecks.length}) {showWarnings ? '▾' : '▸'}</span>
          </button>
          <span style={{ fontSize: 8.5, color: '#64748b' }}>Pre-plot checkpoints gate this view · click to expand details</span>
          <span style={{ marginLeft: 'auto', display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
            <span style={labelStyle}>Compare</span>
            <span style={{ fontSize: 9.5, color: '#cbd5e1' }}>Current {activePeriod} <span style={{ color: '#64748b' }}>⇄</span> Prior {activePeriod} — horizontal side-by-side</span>
          </span>
        </div>
        {showWarnings && (
          <div data-testid="checkpoint-details" style={{ borderTop: '1px solid #182030', paddingTop: 5, display: 'flex', flexDirection: 'column', gap: 3 }}>
            {[...warnChecks, ...failChecks].map(c => (
              <div key={c.id} style={{ fontSize: 9, color: c.status === 'FAIL' ? '#f87171' : '#f59e0b', display: 'flex', gap: 8 }}>
                <b style={{ minWidth: 160 }}>{c.id}</b><span style={{ color: '#94a3b8' }}>{c.message}</span>
              </div>
            ))}
            {warnChecks.length + failChecks.length === 0 && <span style={{ fontSize: 9, color: '#4ade80' }}>All checkpoints passed.</span>}
          </div>
        )}

        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          {tab !== 'sectors' && (
            <>
              <span style={labelStyle}>Colour</span>
              <div style={{ display: 'flex', gap: 3 }}>
                {([['return', 'Return'], ['delta', 'Δ pp']] as [StockBasis, string][]).map(([k, l]) => (
                  <button key={k} data-testid={`stock-basis-${k}`} onClick={() => setStockBasis(k)} style={btn(stockBasis === k)}>{l}</button>
                ))}
              </div>
            </>
          )}
          {tab === 'sectors' && (
            <>
              <span style={labelStyle}>Metric</span>
              {([['price', 'Price return'], ['turnover', 'Turnover-share'], ['cmf', 'Directional turnover (CMF)']] as [SectorMetric, string][]).map(([k, l]) => (
                <button key={k} data-testid={`sector-metric-${k}`} onClick={() => setSectorMetric(k)} style={btn(sectorMetric === k)}>{l}</button>
              ))}
            </>
          )}
          {tab !== 'sectors' && (
            <>
              <span style={{ width: 1, height: 14, background: '#1e293b' }} />
              <span style={labelStyle}>Universe</span>
              <div style={{ display: 'flex', gap: 3 }} data-testid="universe-toggle">
                <button data-testid="universe-top500" onClick={() => setUniverse('top500')} style={btn(universe === 'top500')}>Top 500 non-ETF</button>
                <button data-testid="universe-all" onClick={() => setUniverse('all')} style={btn(universe === 'all', '#8b5cf6')}>All non-ETF</button>
              </div>
              <span style={{ fontSize: 8.5, color: '#64748b' }}>ETFs excluded</span>
            </>
          )}
          <input data-testid="heatmap-search" value={search} onChange={e => setSearch(e.target.value)} placeholder="Filter symbol / sector"
            style={{ marginLeft: 'auto', background: '#0a0f18', border: '1px solid #263043', borderRadius: 4, color: '#e2e8f0', fontSize: 9.5, padding: '3px 7px', width: 160, outline: 'none', fontFamily: 'inherit' }} />
        </div>
      </div>

      {/* Side-by-side horizontal maps + evidence drawer */}
      <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          {niftyIndex && tab === 'nifty50' && (
            <div style={{ ...panel, padding: '5px 9px', marginBottom: 6, display: 'flex', gap: 10, alignItems: 'center', fontSize: 9.5, flexWrap: 'wrap' }}>
              <b style={{ color: '#93c5fd' }}>{niftyIndex.name}</b>
              <span style={{ color: '#94a3b8' }}>close {fmtNum(niftyIndex.close, 2)} · current {activePeriod} <b style={{ color: (niftyIndex.return_pct ?? 0) >= 0 ? '#4ade80' : '#f87171' }}>{fmtPct(niftyIndex.return_pct)}</b> · prior {fmtPct(niftyIndex.prior_return_pct)} · Δ {fmtPp(niftyIndex.delta_pp)}</span>
              <span style={{ color: '#64748b', marginLeft: 'auto' }}>source {niftyIndex.source} · click NIFTY 50 header for contributors</span>
            </div>
          )}
          <div data-testid="heatmap-pair" style={{ display: 'flex', gap: 8, overflowX: 'auto', alignItems: 'stretch' }}>
            {([
              ['current', 'CURRENT', currentGroups, '#22c55e', 'NOW'],
              ['prior', 'PRIOR', priorGroups, '#94a3b8', 'BASELINE'],
            ] as [Side, string, GroupSpec[], string, string][]).map(([side, title, groups, col, tag]) => (
              <div key={side} style={{ ...panel, padding: 7, flex: '1 0 0', minWidth: 480, display: 'flex', flexDirection: 'column' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 7, marginBottom: 5, padding: '0 1px' }}>
                  <span style={{ fontSize: 10.5, fontWeight: 800, letterSpacing: .6, color: '#f1f5f9' }} data-testid={`heatmap-side-${side}`}>{title} · {activePeriod}</span>
                  <span style={{ fontSize: 9, color: '#94a3b8' }}>
                    {side === 'current' ? `${windowInfo?.current_window.start} → ${windowInfo?.current_window.end}` : `${windowInfo?.prior_window.start} → ${windowInfo?.prior_window.end}`}
                  </span>
                  <span style={{ marginLeft: 'auto', fontSize: 8, padding: '1px 6px', borderRadius: 4, border: `1px solid ${col}55`, color: col, background: `${col}14`, fontWeight: 700 }}>{tag}</span>
                </div>
                {blocking ? (
                  <div data-testid="heat-blocked" style={{ padding: 18, border: '1px solid #ef444455', background: '#ef444410', borderRadius: 6, color: '#fca5a5', fontSize: 11 }}>
                    Blocked by data checkpoint <b>{blocking.id}</b>: {blocking.message}
                  </div>
                ) : activeQ.isLoading ? (
                  <div style={{ padding: 24, color: '#94a3b8', fontSize: 11 }}>Loading heat map…</div>
                ) : activeQ.isError ? (
                  <div style={{ padding: 24, color: '#f87171', fontSize: 11 }}>Heat map unavailable. {String((activeQ.error as Error)?.message ?? '')}</div>
                ) : groups.length === 0 || groups.every(g => g.items.length === 0) ? (
                  <div style={{ padding: 24, color: '#94a3b8', fontSize: 11 }}>No tiles match this filter/universe.</div>
                ) : (
                  <Treemap groups={groups} height={tab === 'sectors' ? 480 : 540} />
                )}
              </div>
            ))}
          </div>
          {tab === 'stocks' && (
            <div style={{ fontSize: 9, color: '#64748b', marginTop: 5, lineHeight: 1.5 }}>
              Adjusted NSE history · {universe === 'top500' ? 'top 500 non-ETF by 20D avg traded value' : 'all non-ETF universe'} · tile size = 20D avg traded value (close × volume) · ETFs excluded · unclassified names stay under Others.
            </div>
          )}
          {tab === 'sectors' && sectorsQ.data && !blocking && (
            <div style={{ fontSize: 9, color: '#64748b', marginTop: 5, lineHeight: 1.5 }}>
              {sectorMetric === 'price' ? 'Compounded equal-weight constituent return.' : sectorMetric === 'turnover' ? 'Sector share of non-ETF traded value; real activity, not direction.' : 'CMF directional turnover pressure — price-volume proxy, not FII/DII flow.'}{' '}
              Mapped market turnover {fmtCr(sectorsQ.data.market_turnover_cr)} (prior {fmtCr(sectorsQ.data.market_turnover_prior_cr)}) · {overview?.classification.source} · {overview?.classification.mapped_symbols} mapped · {overview?.classification.others_symbols} in Others · {overview?.classification.etf_excluded} ETFs excluded.
            </div>
          )}
        </div>

        {drawerOpen && (
          <div style={{ ...panel, padding: 11, width: 400, maxWidth: '40vw', position: 'sticky', top: 8, maxHeight: 'calc(100vh - 30px)', overflowY: 'auto' }}>
            {selectedStock ? (
              <StockEvidence tile={selectedStock} period={activePeriod} onClose={() => setSelectedStock(null)} />
            ) : selectedSector ? (
              <SectorEvidenceDrawer sector={selectedSector} period={activePeriod} metric={sectorMetric} onClose={() => setSelectedSector(null)} />
            ) : niftyIndexOpen ? (
              <NiftyIndexDrawer period={activePeriod} onClose={() => setNiftyIndexOpen(false)} />
            ) : null}
          </div>
        )}
      </div>

      {/* Shared legend */}
      <div style={{ ...panel, padding: '5px 9px', display: 'flex', alignItems: 'center', gap: 12, fontSize: 8.5, color: '#94a3b8', flexWrap: 'wrap' }}>
        <span style={labelStyle}>Shared colour scale</span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <span style={{ color: '#f87171' }}>{legend.kind === 'return' ? `−${legend.maxAbs.toFixed(1)}%` : `−${legend.maxAbs.toFixed(2)}`}</span>
          <span style={{ width: 150, height: 8, borderRadius: 4, background: 'linear-gradient(90deg,#b91c1c,#232a3a 50%,#15803d)', display: 'inline-block' }} />
          <span style={{ color: '#4ade80' }}>{legend.kind === 'return' ? `+${legend.maxAbs.toFixed(1)}%` : `+${legend.maxAbs.toFixed(2)}`}</span>
        </span>
        <span>Both maps use identical tile layout, tile sizes (20D avg traded value) and the same colour scale. Δ badge/pp = Current {activePeriod} − Prior {activePeriod}. Click any tile for stock-level evidence.</span>
      </div>
    </div>
  )
}

export default HeatMapPage
