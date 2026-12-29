/**
 * ReportPage — Corporate Equity Intelligence Report (v4)
 * A4 paged report designed for screen review and PDF print.
 * All values are sourced from the live API; heuristic sections are marked non-actionable.
 */

import { useParams, Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  api, fetchStockDetail, fetchStockCorpActions, fetchStockAnnouncements,
  type Announcement,
} from '../api/client'
import reportCss from './ReportPage.css?raw'

// ── Kundli types ──────────────────────────────────────────────────────────────
interface KPlanet {
  longitude: number; sign: string; degree: number; house: number
  nakshatra: string; pada: number; nakshatra_lord: string; dignity: string; retrograde: boolean
}
interface KDashaEntry { planet: string; start_date: string; end_date: string; start?: number; end?: number }
interface KHouseData {
  sign: string; lord: string; lord_house: number | null; lord_dignity: string
  occupants: string[]; strength: string; signification: string
}
interface KYoga { name: string; effect: string; score: number; signal: string }
interface KundliData {
  entity: { type: string; name: string; inception_date: string; inception_time: string }
  lagna: { sign: string; degree: number; lord: string; full_longitude: number }
  planets: Record<string, KPlanet>
  current_dasha: {
    mahadasha: KDashaEntry; antardasha: KDashaEntry; pratyantardasha: KDashaEntry
    all_mahadashas: KDashaEntry[]
  }
  financial_houses: Record<string, KHouseData>
  yogas: KYoga[]
  transits?: Record<string, { current_sign: string; natal_sign: string; aspect: string }>
  astro_score: number; astro_action: string
  astro_action_code?: string; astro_action_label?: string
  computed_date?: string
  boundary_note?: string
}
interface KGannData {
  square_of_9: { current_degree: number; nearest_angle: string; current_price?: number }
  gann_levels: {
    current_price?: number; resistance: number[]; support: number[]; key_r1: number | null; key_s1: number | null
  }
  time_cycles: { current_sun_degree: number; fixed_future_dates: Record<string, string> }
  planetary_lines: Record<string, { longitude: number; base_price: number }>
}
interface KInterpretation {
  signal: string; signal_code?: string; signal_label?: string; astro_score: number
  bullish_factors?: string[]; bearish_factors?: string[]
  dasha_outlook?: Array<{ period: string; start: string; end: string; outlook: string }>
  narrative?: string; yogas?: string[]; boundary_note?: string
}
interface KundliResponse { kundli: KundliData; gann: KGannData | null; interpretation: KInterpretation }
type Bar = { time: string | number; open: number; high: number; low: number; close: number; volume: number }

// ── Fetchers ──────────────────────────────────────────────────────────────────
const fetchOhlcv = (sym: string) =>
  api.get<{ bars: Bar[] }>('/charts/ohlcv', { params: { symbol: sym, timeframe: '1D' } }).then(r => r.data)
const fetchKundli = (sym: string) =>
  api.get<KundliResponse>(`/stocks/${sym}/kundli`).then(r => r.data)

// ── Formatting / helpers ──────────────────────────────────────────────────────
const TOOLBAR = { bg: '#0F172A', border: '#1E293B', text: '#94A3B8', btnBg: '#1E3A5F', btnText: '#60A5FA' }

const num = (v: unknown): number | null => {
  if (v === null || v === undefined || v === '' || typeof v === 'boolean') return null
  const n = typeof v === 'number' ? v : Number(v)
  return Number.isFinite(n) ? n : null
}
const n0 = (v: unknown, fallback = 0): number => num(v) ?? fallback
const str = (v: unknown, fallback = ''): string => {
  if (v === null || v === undefined) return fallback
  const s = String(v).trim()
  return s === '' || s.toLowerCase() === 'nan' || s === 'None' ? fallback : s
}
const fieldNum = (o: Record<string, unknown>, k: string, fb = 0): number => num(o[k]) ?? fb

const titleCase = (s: string) => s
  .replace(/_/g, ' ')
  .toLowerCase()
  .replace(/\b\w/g, c => c.toUpperCase())
  .replace(/\bAnd\b/g, 'and')
  .replace(/\bOr\b/g, 'or')

const fmtNum = (v: unknown, dp = 2): string => {
  const n = num(v)
  if (n == null) return '--'
  return n.toLocaleString('en-IN', { minimumFractionDigits: dp, maximumFractionDigits: dp })
}
const fmtInt = (v: unknown): string => {
  const n = num(v)
  if (n == null) return '--'
  return Math.round(n).toLocaleString('en-IN')
}
const fmtRs = (v: unknown, dp = 2): string => {
  const n = num(v)
  if (n == null) return '--'
  return `₹${fmtNum(n, dp)}`
}
const fmtPct = (v: unknown, dp = 1, signed = true): string => {
  const n = num(v)
  if (n == null) return '--'
  const r = Math.round(n * 10 ** dp) / 10 ** dp
  const val = Object.is(r, -0) ? 0 : r
  return `${val > 0 && signed ? '+' : ''}${val.toFixed(dp)}%`
}
const fmtPp = (v: unknown, dp = 2): string => {
  const n = num(v)
  if (n == null) return '--'
  const r = Math.round(n * 10 ** dp) / 10 ** dp
  const val = Object.is(r, -0) ? 0 : r
  return `${val > 0 ? '+' : ''}${val.toFixed(dp)}pp`
}
const fmtVol = (v: unknown): string => {
  const n = num(v)
  if (n == null) return '--'
  if (n >= 1e6) return `${(n / 1e6).toFixed(2)}M`
  if (n >= 1e3) return `${Math.round(n / 1e3)}K`
  return String(Math.round(n))
}
const dateShort = (v: unknown): string => str(v).slice(0, 10) || '--'
const dateLong = (v: unknown): string => {
  const s = dateShort(v)
  if (s === '--') return '--'
  const d = new Date(`${s}T00:00:00`)
  if (Number.isNaN(d.getTime())) return s
  return d.toLocaleDateString('en-IN', { day: '2-digit', month: 'long', year: 'numeric' })
}
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const fmtDayMonth = (v: unknown): string => {
  const s = dateShort(v)
  if (s === '--') return ''
  const d = new Date(`${s}T00:00:00Z`)
  if (Number.isNaN(d.getTime())) return s
  return `${String(d.getUTCDate()).padStart(2, '0')} ${MONTHS[d.getUTCMonth()]}`
}

const parseSignals = (raw: unknown): string[] => {
  if (Array.isArray(raw)) return raw.map(x => String(x)).filter(Boolean)
  if (typeof raw === 'string') {
    try {
      const parsed = JSON.parse(raw.replace(/'/g, '"'))
      if (Array.isArray(parsed)) return parsed.map(x => String(x)).filter(Boolean)
    } catch { /* fall through */ }
    return raw.split(',').map(s => s.trim()).filter(Boolean)
  }
  return []
}

const scoreTone = (v: number): 'green' | 'amber' | 'red' => (v >= 65 ? 'green' : v >= 42 ? 'amber' : 'red')
const valuationTone = (v: number): 'green' | 'amber' | 'red' => (v >= 65 ? 'green' : v >= 42 ? 'amber' : 'red')
const toneColor = (tone: 'green' | 'amber' | 'red' | 'purple' | 'slate'): string => {
  if (tone === 'green') return 'var(--green)'
  if (tone === 'amber') return 'var(--amber)'
  if (tone === 'red') return 'var(--red)'
  if (tone === 'purple') return 'var(--purple)'
  return 'var(--steel)'
}

// ── Chart components ──────────────────────────────────────────────────────────
function movingAverage(values: number[], period: number): Array<number | null> {
  const out: Array<number | null> = new Array(values.length).fill(null)
  let sum = 0
  for (let i = 0; i < values.length; i += 1) {
    sum += values[i]
    if (i >= period) sum -= values[i - period]
    if (i >= period - 1) out[i] = sum / period
  }
  return out
}

function PriceChart({ bars, keyLevels }: { bars: Bar[]; keyLevels: Record<string, unknown> }) {
  if (!bars || bars.length < 2) {
    return <div style={{ padding: '24px 0', textAlign: 'center', color: 'var(--muted)' }}>Price history unavailable.</div>
  }
  const closes = bars.map(b => n0(b.close))
  const dma20 = movingAverage(closes, 20)
  const dma50 = movingAverage(closes, 50)
  const dma200 = movingAverage(closes, 200)
  const enriched = bars.map((b, i) => ({
    time: b.time, open: n0(b.open), high: n0(b.high), low: n0(b.low), close: n0(b.close), volume: n0(b.volume),
    dma20: dma20[i], dma50: dma50[i], dma200: dma200[i],
  }))
  const vis = enriched.slice(-130)
  const n = vis.length
  const W = 700, H = 292
  const PL = 6, PR = 640, PT = 10, PB = 198
  const VT = 214, VB = 260
  const pw = PR - PL, ph = PB - PT
  const vals: number[] = []
  vis.forEach(v => {
    vals.push(v.low, v.high)
    if (v.dma20 != null) vals.push(v.dma20)
    if (v.dma50 != null) vals.push(v.dma50)
    if (v.dma200 != null) vals.push(v.dma200)
  })
  const lo = Math.min(...vals), hi = Math.max(...vals)
  const pad = (hi - lo) * 0.07 || 1
  const ymin = lo - pad, ymax = hi + pad
  const yp = (v: number) => PT + ((ymax - v) / (ymax - ymin)) * ph
  const step = pw / n
  const cw = Math.max(1.8, step * 0.58)
  const ticks = [0, 1, 2, 3, 4].map(i => ymin + ((ymax - ymin) * i) / 4)

  const r1 = num(keyLevels.conf_res_1)
  const s1 = num(keyLevels.conf_sup_1)
  const vmax = Math.max(...vis.map(v => v.volume), 1)
  const dmaLines: Array<{ key: string; color: string; data: Array<number | null> }> = [
    { key: 'dma20', color: '#2C5F8A', data: vis.map(v => v.dma20) },
    { key: 'dma50', color: '#B07A2A', data: vis.map(v => v.dma50) },
    { key: 'dma200', color: '#6A5A9A', data: vis.map(v => v.dma200) },
  ]
  const lastClose = vis[n - 1].close
  const lastY = yp(lastClose)

  return (
    <svg viewBox={`0 0 ${W} ${H}`} xmlns="http://www.w3.org/2000/svg" className="price-chart">
      <defs>
        <linearGradient id="rpVolUp" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#2F6B57" stopOpacity=".45" />
          <stop offset="1" stopColor="#2F6B57" stopOpacity=".10" />
        </linearGradient>
        <linearGradient id="rpVolDn" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#B23A32" stopOpacity=".42" />
          <stop offset="1" stopColor="#B23A32" stopOpacity=".10" />
        </linearGradient>
      </defs>
      {ticks.map((v, i) => {
        const y = yp(v)
        return (
          <g key={`grid-${i}`}>
            <line x1={PL} y1={y} x2={PR} y2={y} stroke="#E7EBEF" strokeWidth={1} />
            <text x={PR + 5} y={y + 3} fontSize="8.4" fill="#6A7886" fontFamily="Consolas,monospace">{fmtInt(v)}</text>
          </g>
        )
      })}
      {[{ v: r1, label: 'R1', color: '#B23A32' }, { v: s1, label: 'S1', color: '#2F6B57' }].map(({ v, label, color }) => {
        if (v == null || v <= ymin || v >= ymax) return null
        const y = yp(v)
        return (
          <g key={label}>
            <line x1={PL} y1={y} x2={PR} y2={y} stroke={color} strokeWidth={1} strokeDasharray="5 4" opacity=".85" />
            <rect x={PL + 3} y={y - 13.5} width="68" height="12.5" rx="2.5" fill="#FFFFFF" stroke={color} strokeOpacity=".35" />
            <text x={PL + 7} y={y - 4.5} fontSize="8.1" fontWeight={700} fill={color} fontFamily="Lato,Arial">{label} {fmtNum(v, 2)}</text>
          </g>
        )
      })}
      {vis.map((row, i) => {
        const x = PL + i * step + step / 2
        const h = (row.volume / vmax) * (VB - VT)
        const up = row.close >= row.open
        return <rect key={`vol-${i}`} x={x - cw / 2} y={VB - h} width={cw} height={Math.max(h, 0)} fill={up ? 'url(#rpVolUp)' : 'url(#rpVolDn)'} />
      })}
      <line x1={PL} y1={VB} x2={PR} y2={VB} stroke="#DCE3EA" strokeWidth={1} />
      <text x={PR + 5} y={VT + 7} fontSize="7.8" fill="#7B8894" fontFamily="Lato,Arial">Vol</text>
      {vis.map((row, i) => {
        const x = PL + i * step + step / 2
        const up = row.close >= row.open
        const color = up ? '#2F6B57' : '#B23A32'
        const top = yp(Math.max(row.open, row.close))
        const bot = yp(Math.min(row.open, row.close))
        const bh = Math.max(1, bot - top)
        return (
          <g key={`candle-${i}`}>
            <line x1={x} y1={yp(row.high)} x2={x} y2={yp(row.low)} stroke={color} strokeWidth={1} />
            <rect x={x - cw / 2} y={top} width={cw} height={bh} fill={color} rx="0.4" />
          </g>
        )
      })}
      {dmaLines.map(line => {
        const pts = line.data.map((v, i) => (v == null ? null : `${(PL + i * step + step / 2).toFixed(1)},${yp(v).toFixed(1)}`)).filter(Boolean).join(' ')
        if (!pts) return null
        return <polyline key={line.key} fill="none" stroke={line.color} strokeWidth={1.45} strokeLinejoin="round" strokeLinecap="round" points={pts} opacity=".95" />
      })}
      {vis.map((row, idx) => {
        if (!(idx % 26 === 0 || idx === n - 1)) return null
        const x = idx === n - 1 ? PR - 2 : idx === 0 ? PL : PL + idx * step + step / 2
        const anchor = idx === n - 1 ? 'end' : idx === 0 ? 'start' : 'middle'
        return (
          <text key={`x-${idx}`} x={x} y={283} fontSize="8.2" fill="#6A7886" textAnchor={anchor} fontFamily="Lato,Arial">
            {fmtDayMonth(row.time)}
          </text>
        )
      })}
      <line x1={PL} y1={lastY} x2={PR} y2={lastY} stroke="#1B3A57" strokeWidth=".8" strokeDasharray="2 3" opacity=".55" />
      <rect x={PR + 3} y={lastY - 7} width="51" height="14" rx="2.5" fill="#12304A" />
      <text x={PR + 28.5} y={lastY + 2.7} fontSize="7.9" fill="#FFFFFF" textAnchor="middle" fontWeight={700} fontFamily="Consolas,monospace">
        {fmtNum(lastClose, 2)}
      </text>
    </svg>
  )
}

interface QPoint { label: string; date: string; rev: number; pat: number }

function EarningsChart({ quarters }: { quarters: Record<string, unknown>[] }) {
  const q: QPoint[] = quarters
    .map(r => {
      const rev = num(r.revenue_cr) ?? num(r.revenue) ?? 0
      const pat = num(r.net_profit_attributable_cr) ?? num(r.net_profit_cr) ?? num(r.net_profit) ?? 0
      return { label: str(r.window_label) || dateShort(r.date_end), date: dateShort(r.date_end), rev, pat }
    })
    .filter(x => x.rev !== 0 || x.pat !== 0)
    .sort((a, b) => a.date.localeCompare(b.date))
    .slice(-8)
  if (q.length === 0) {
    return <div style={{ padding: '22px 0', textAlign: 'center', color: 'var(--muted)' }}>Quarterly history unavailable.</div>
  }
  const EW = 430, EH = 172
  const EL = 36, ER = 34, ET = 8, EB = 30
  const plotTop = ET, plotBottom = EH - EB
  const eph = plotBottom - plotTop
  const epw = EW - EL - ER
  const rawRevMax = Math.max(...q.map(d => d.rev), 1) * 1.12
  const revPow = 10 ** Math.floor(Math.log10(rawRevMax))
  const revFrac = rawRevMax / revPow
  const revNice = revFrac <= 1 ? 1 : revFrac <= 1.5 ? 1.5 : revFrac <= 2 ? 2 : revFrac <= 2.5 ? 2.5 : revFrac <= 3 ? 3 : revFrac <= 4 ? 4 : revFrac <= 5 ? 5 : revFrac <= 6 ? 6 : revFrac <= 8 ? 8 : 10
  const revMax = revNice * revPow
  const maxPat = Math.max(...q.map(d => d.pat), 0)
  const minPat = Math.min(...q.map(d => d.pat), 0)
  const patStep = 50
  const patMax = Math.max(Math.ceil((maxPat * 1.25) / patStep) * patStep, patStep)
  const patMin = Math.floor((minPat * 1.25) / patStep) * patStep
  const patSpan = Math.max(patMax - patMin, 1)
  const yRev = (v: number) => plotBottom - (v / revMax) * eph
  const yPat = (v: number) => plotBottom - ((v - patMin) / patSpan) * eph
  const xstep = epw / q.length
  const bw = Math.min(18, xstep * 0.46)
  const zeroY = yPat(0)
  const patPts = q.map((d, i) => `${(EL + i * xstep + xstep / 2).toFixed(1)},${yPat(d.pat).toFixed(1)}`).join(' ')
  return (
    <svg viewBox={`0 0 ${EW} ${EH}`} xmlns="http://www.w3.org/2000/svg" className="earn-chart">
      {[0, 1, 2, 3, 4].map(i => {
        const frac = i / 4
        const y = plotTop + eph * frac
        return (
          <g key={`eg-${i}`}>
            <line x1={EL} y1={y} x2={EW - ER} y2={y} stroke="#E7EBEF" strokeWidth={1} />
            <text x={EL - 5} y={y + 3} fontSize="7.3" fill="#6A7886" textAnchor="end" fontFamily="Consolas,monospace">{fmtInt(revMax * (1 - frac))}</text>
          </g>
        )
      })}
      {[patMax, 0, patMin].filter((pv, i, arr) => arr.indexOf(pv) === i).map((pv, i) => {
        const py = yPat(pv)
        return (
          <text key={`patlab-${i}-${pv}`} x={EW - ER + 5} y={py + 3} fontSize="7" fill="#2F6B57" fontFamily="Consolas,monospace">{fmtInt(pv)}</text>
        )
      })}
      <line x1={EL} y1={zeroY} x2={EW - ER} y2={zeroY} stroke="#A9B4BF" strokeWidth={1} strokeDasharray="3 3" />
      {q.map((d, i) => {
        const x = EL + i * xstep + xstep / 2
        const top = yRev(d.rev)
        return (
          <g key={`bar-${i}`}>
            <rect x={x - bw / 2} y={top} width={bw} height={plotBottom - top} rx="1.5" fill={i === q.length - 1 ? '#2C5F8A' : '#C9D6E3'} />
            <text x={x} y={plotBottom + 12} fontSize="7.1" fill="#6A7886" textAnchor="middle" fontFamily="Lato,Arial">{d.label}</text>
          </g>
        )
      })}
      <polyline fill="none" stroke="#2F6B57" strokeWidth={1.65} strokeLinejoin="round" points={patPts} />
      {q.map((d, i) => {
        const x = EL + i * xstep + xstep / 2
        const y = yPat(d.pat)
        const col = d.pat < 0 ? '#B23A32' : '#2F6B57'
        return (
          <g key={`dot-${i}`}>
            <circle cx={x} cy={y} r="2.6" fill="#FFFFFF" stroke={col} strokeWidth={1.5} />
            {d.pat < 0 && (
              <text x={x + 3} y={y + 10} fontSize="7.2" fontWeight={700} fill="#B23A32" textAnchor="middle" fontFamily="Consolas,monospace">{fmtInt(d.pat)}</text>
            )}
          </g>
        )
      })}
      <text x={EL + (q.length - 1) * xstep + xstep / 2} y={yRev(q[q.length - 1].rev) - 4} fontSize="7.7" fontWeight={700} fill="#12304A" textAnchor="middle" fontFamily="Consolas,monospace">
        {fmtInt(q[q.length - 1].rev)}
      </text>
    </svg>
  )
}

function RangeMap({ kl, price }: { kl: Record<string, unknown>; price: number }) {
  const r1 = num(kl.conf_res_1), r2 = num(kl.conf_res_2)
  const s1 = num(kl.conf_sup_1), s2 = num(kl.conf_sup_2)
  if (r1 == null || r2 == null || s1 == null || s2 == null || price <= 0) return null
  const W = 400, H = 150
  const lo = s2 - 12, hi = r2 + 12
  const xm = (v: number) => 24 + ((v - lo) / (hi - lo)) * (W - 48)
  const cmpX = xm(price)
  const levels: Array<{ val: number; label: string; color: string; pos: 'above' | 'below' }> = [
    { val: s2, label: 'S2', color: '#2F6B57', pos: 'below' },
    { val: s1, label: 'S1', color: '#2F6B57', pos: 'below' },
    { val: price, label: 'CMP', color: '#12304A', pos: 'above' },
    { val: r1, label: 'R1', color: '#B23A32', pos: 'above' },
    { val: r2, label: 'R2', color: '#B23A32', pos: 'below' },
  ]
  return (
    <svg viewBox={`0 0 ${W} ${H}`} xmlns="http://www.w3.org/2000/svg" className="range-map">
      <rect x={24} y={68} width={Math.max(cmpX - 24, 0)} height={14} rx={7} fill="#EDF5F0" />
      <rect x={cmpX} y={68} width={Math.max(W - 24 - cmpX, 0)} height={14} rx={7} fill="#FBEFEE" />
      <line x1={24} y1={75} x2={W - 24} y2={75} stroke="#C4CFDA" strokeWidth={1} />
      {levels.map(({ val, label, color, pos }) => {
        const x = xm(val)
        if (label === 'CMP') {
          return (
            <g key="cmp">
              <line x1={x} y1={48} x2={x} y2={108} stroke="#12304A" strokeWidth={1.2} strokeDasharray="3 3" />
              <rect x={x - 32} y={30} width="64" height="27" rx="4" fill="#12304A" />
              <text x={x} y={41.5} fontSize="7.5" fill="#B9C9D8" textAnchor="middle" fontWeight={700} fontFamily="Lato,Arial">CMP</text>
              <text x={x} y={52} fontSize="10" fill="#FFFFFF" textAnchor="middle" fontWeight={700} fontFamily="Consolas,monospace">{fmtNum(val, 2)}</text>
            </g>
          )
        }
        const ty = pos === 'below' ? 102 : label === 'R1' ? 28 : 5
        return (
          <g key={label}>
            <line x1={x} y1={60} x2={x} y2={92} stroke={color} strokeWidth={1.3} />
            <circle cx={x} cy={75} r="4.2" fill="#FFFFFF" stroke={color} strokeWidth={1.8} />
            <rect x={x - 30} y={ty} width="60" height="28" rx="4" fill="#FFFFFF" stroke={color} strokeOpacity=".22" />
            <text x={x} y={ty + 11} fontSize="7.4" fill={color} textAnchor="middle" fontWeight={700} fontFamily="Lato,Arial">{label}</text>
            <text x={x} y={ty + 22.5} fontSize="8.8" fill="#12212E" textAnchor="middle" fontWeight={700} fontFamily="Consolas,monospace">{fmtNum(val, 2)}</text>
          </g>
        )
      })}
    </svg>
  )
}

function openPrintWindow(symbol: string) {
  const el = document.getElementById('report-printable')
  if (!el) { window.print(); return }
  const win = window.open('', '_blank', 'width=900,height=1200')
  if (!win) { window.print(); return }
  win.document.write(
    `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>${symbol} — Equity Intelligence Report</title>`
    + `<style>${reportCss}</style>`
    + '<style>html,body{margin:0;padding:0;background:#FFFFFF}'
    + '@media print{.report-root{padding:0!important;background:#fff!important}.report-root .page{margin:0 auto!important;box-shadow:none!important}}</style>'
    + `</head><body><div class="report-root">${el.innerHTML}</div></body></html>`,
  )
  win.document.close()
  setTimeout(() => { win.focus(); win.print() }, 700)
}

// ── Report page ───────────────────────────────────────────────────────────────
export function ReportPage() {
  const { symbol: urlSym } = useParams<{ symbol?: string }>()
  const symbol = (urlSym ?? '').toUpperCase()

  const { data: detail, isLoading: dLoading } = useQuery({ queryKey: ['stock', symbol], queryFn: () => fetchStockDetail(symbol), enabled: !!symbol, staleTime: 5 * 60_000 })
  const { data: ohlcvData } = useQuery({ queryKey: ['ohlcv', symbol], queryFn: () => fetchOhlcv(symbol), enabled: !!symbol, staleTime: 5 * 60_000 })
  const { data: corpActData } = useQuery({ queryKey: ['ca', symbol, 1], queryFn: () => fetchStockCorpActions(symbol, 1), enabled: !!symbol, staleTime: 10 * 60_000 })
  const { data: annData } = useQuery({ queryKey: ['ann', symbol, 10], queryFn: () => fetchStockAnnouncements(symbol, 10), enabled: !!symbol, staleTime: 10 * 60_000 })
  const { data: kundliData, isLoading: kLoading } = useQuery({ queryKey: ['kundli', symbol], queryFn: () => fetchKundli(symbol), enabled: !!symbol, staleTime: 60 * 60_000 })

  const toolbar = (
    <div className="no-print" style={{ position: 'sticky', top: 0, zIndex: 100, background: TOOLBAR.bg, borderBottom: `1px solid ${TOOLBAR.border}`, padding: '8px 16px', display: 'flex', alignItems: 'center', gap: 12 }}>
      <Link to={symbol ? `/stocks/${symbol}` : '/stocks'} style={{ color: TOOLBAR.text, fontSize: 12, textDecoration: 'none' }}>&larr; Back to {symbol || 'Stocks'}</Link>
      <div style={{ flex: 1 }} />
      {(dLoading || kLoading) && <span style={{ fontSize: 11, color: '#94A3B8' }}>Loading{kLoading ? ' kundli' : ''}…</span>}
      {(['Print / Download PDF', 'Download PDF'] as const).map(label => (
        <button key={label} onClick={() => openPrintWindow(symbol)} disabled={dLoading || kLoading} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '7px 16px', borderRadius: 5, border: `1px solid ${TOOLBAR.btnBg}`, background: TOOLBAR.btnBg, color: TOOLBAR.btnText, cursor: 'pointer', fontSize: 12, fontWeight: 600 }}>
          <svg width={13} height={13} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2}><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><polyline points="14 2 14 8 20 8" /></svg>
          {label}
        </button>
      ))}
    </div>
  )

  if (!detail) {
    return (
      <div style={{ background: '#0F172A', minHeight: '100%' }}>
        <style>{reportCss}</style>
        {toolbar}
        <div style={{ display: 'flex', justifyContent: 'center', padding: '60px 16px', color: '#94A3B8', fontSize: 13 }}>
          {dLoading ? 'Loading report…' : `Report data unavailable for ${symbol || 'this symbol'}.`}
        </div>
      </div>
    )
  }

  const d = detail as unknown as Record<string, unknown>
  const fun = (d.fundamentals ?? {}) as Record<string, unknown>
  const tec = (d.technical ?? {}) as Record<string, unknown>
  const ast = (d.astro ?? {}) as Record<string, unknown>
  const mgt = (d.management ?? {}) as Record<string, unknown>
  const ml = (d.ml_scores ?? {}) as Record<string, unknown>
  const comp = (d.components ?? {}) as Record<string, unknown>
  const kl = (d.key_levels ?? {}) as Record<string, unknown>
  const agm = (d.agm ?? {}) as Record<string, unknown>
  const sh = (d.shareholding ?? {}) as Record<string, unknown>
  const thesis = (d.structured_thesis ?? {}) as Record<string, unknown>
  const priceData = (d.price ?? {}) as Record<string, unknown>
  const consensus = (d.consensus ?? {}) as Record<string, unknown>
  const corpConfidence = (d.corporate_confidence ?? {}) as Record<string, unknown>
  const identityRaw = (d.stock_intelligence as Record<string, unknown> | undefined)?.identity
  const identity = (identityRaw ?? {}) as Record<string, unknown>
  const htList = Array.isArray(d.holding_trends) ? (d.holding_trends as Record<string, unknown>[]) : []
  const htPrev = htList.length > 1 ? htList[htList.length - 2] : null

  const bars = (ohlcvData?.bars ?? []) as Bar[]
  const kundli = kundliData?.kundli
  const gann = kundliData?.gann ?? null
  const interp = kundliData?.interpretation ?? null
  const caActions = (Array.isArray(corpActData?.actions) ? corpActData.actions : []) as unknown as Record<string, unknown>[]
  const caSummary = (corpActData && typeof corpActData.summary === 'object' && corpActData.summary ? corpActData.summary : {}) as Record<string, unknown>
  const anns = (annData?.announcements ?? []) as Announcement[]

  const lastBar = bars.length > 0 ? bars[bars.length - 1] : null
  const prevBar = bars.length > 1 ? bars[bars.length - 2] : null
  const price = n0(d.close_now, n0(lastBar?.close))
  const chgAbs = prevBar ? price - n0(prevBar.close, price) : n0(priceData.change_1d_abs)
  const chgPct = prevBar && n0(prevBar.close) > 0
    ? (chgAbs / n0(prevBar.close)) * 100
    : n0(priceData.change_1d_pct)

  const sector = str(d.sector, 'Equity')
  const company = str(identity.company, symbol)
  const isin = str(identity.isin)
  const capCat = titleCase(str(identity.market_cap_category, ''))
  const label = titleCase(str(d.label, 'Watchlist'))
  const bullRunScore = n0(d.bull_run_score, 50)
  const generatedDate = new Date().toLocaleDateString('en-IN', { day: '2-digit', month: 'long', year: 'numeric' })
  const dataDate = lastBar ? dateLong(lastBar.time) : dateLong(fun.price_date ?? d.as_of_date)
  const trendSignal = str(tec.trend_signal, '')
  const astroAction = str(ast.astro_action, '')
  const consensusLabel = str(consensus.consensus_label, '').toUpperCase()
  const consensusScore = num(consensus.consensus_score)
  const confidence = titleCase(str(thesis.confidence, 'Medium'))
  const dominantFactor = str(thesis.dominant_factor, '')
  const verdict = str(thesis.verdict, str(d.label, 'WATCHLIST')).toUpperCase()

  const high52 = n0(tec.high_52w)
  const low52 = n0(tec.low_52w)
  const pos52 = high52 > low52 ? Math.min(100, Math.max(0, ((price - low52) / (high52 - low52)) * 100)) : 50
  const proxHigh = num(tec.prox_52w_high)
  const proxLow = num(tec.prox_52w_low)

  const dma20 = n0(tec.dma_20)
  const dma200 = n0(tec.dma_200)
  const priceScore = fieldNum(comp, 'price_score')
  const mlBull = fieldNum(ml, 'ml_bull_run_score')
  const mlAccum = fieldNum(ml, 'accumulation_score')
  const sectorFlow = fieldNum(comp, 'sector_flow_score')
  const dealScore = fieldNum(comp, 'deal_score')
  const valScore = fieldNum(fun, 'valuation_score')
  const pe = num(fun.pe_ratio)
  const roe = num(fun.roe_pct)
  const roce = num(fun.roce_pct)
  const opm = num(fun.opm_pct)
  const bvps = num(fun.book_value_per_share)
  const revTtm = num(fun.revenue_ttm_cr)
  const patTtm = num(fun.profit_ttm_cr)
  const yoyRev = num(fun.yoy_revenue_pct)
  const yoyPat = num(fun.yoy_profit_pct)
  const mcap = num(fun.market_cap_cr)
  const valLabel = titleCase(str(fun.valuation_label, '—'))

  // Ownership
  const latestShQuarter = str(sh.window_label, '') || (htList.length ? str(htList[htList.length - 1].period, 'Latest') : 'Latest')
  const shItems = [
    { key: 'promoter_pct', label: 'Promoter', color: '#B07A2A' },
    { key: 'fii_pct', label: 'FII', color: '#2C5F8A' },
    { key: 'dii_pct', label: 'DII', color: '#0E6E82' },
    { key: 'public_pct', label: 'Public', color: '#8493A1' },
  ].map(item => {
    const val = fieldNum(sh, item.key)
    const prev = htPrev ? num(htPrev[item.key]) : null
    const delta = prev != null ? val - prev : null
    return { ...item, value: val, delta }
  })
  const promoterDelta = shItems[0].delta
  const diiDelta = shItems[2].delta
  const stackSum = shItems.reduce((sum, it) => sum + it.value, 0) || 1

  // Scorecard
  const scoreItems: Array<{ label: string; value: number; tone: 'green' | 'amber' | 'red' | 'purple' | 'slate'; desc: string; sub: string }> = [
    { label: 'Bull Run', value: bullRunScore, tone: scoreTone(bullRunScore), desc: label, sub: 'Weighted composite' },
    { label: 'Price Score', value: priceScore, tone: scoreTone(priceScore), desc: priceScore >= 65 ? 'Constructive' : priceScore >= 42 ? 'Average' : 'Weak', sub: 'Momentum & trend' },
    { label: 'ML Bull Run', value: mlBull, tone: scoreTone(mlBull), desc: mlBull >= 65 ? 'Strong' : mlBull >= 42 ? 'Moderate' : 'Low', sub: 'XGB + LGBM ensemble' },
    { label: 'ML Accumulation', value: mlAccum, tone: scoreTone(mlAccum), desc: mlAccum >= 65 ? 'High' : mlAccum >= 42 ? 'Moderate' : 'Low', sub: 'Flow & positioning' },
    { label: 'Sector Flow', value: sectorFlow, tone: scoreTone(sectorFlow), desc: sectorFlow >= 65 ? 'Strong' : sectorFlow >= 42 ? 'Neutral' : 'Weak', sub: `${sector} sector rotation` },
    { label: 'Deal Score', value: dealScore, tone: scoreTone(dealScore), desc: dealScore >= 65 ? 'Active' : dealScore >= 42 ? 'Neutral' : 'Low', sub: 'Institutional deals' },
    { label: 'Valuation', value: valScore, tone: valuationTone(valScore), desc: valLabel, sub: `TTM basis · ${valScore.toFixed(1)} / 100` },
    { label: 'Vedic Astro', value: num(kundli?.astro_score) ?? 0, tone: 'purple', desc: kundli?.astro_action_label ?? kundli?.astro_action ?? 'N/A', sub: 'Natal + transit blend' },
  ]

  // Thesis lists + derived additions
  const bullList = parseSignals(thesis.bull_signals)
  const bearList = parseSignals(thesis.bear_signals)
  if (bullList.length < 3 && priceScore > 0) {
    bullList.push(`Price score ${Math.round(priceScore)}; ${fmtPct(tec.vs_dma_50)} vs 50-DMA`)
  }
  if (bullList.length < 2 && dma20 > 0) bullList.push(`${fmtPct(((price - dma20) / dma20) * 100)} vs 20-DMA`)
  if (bearList.length < 3 && yoyPat != null) bearList.push(`TTM PAT ${fmtPct(yoyPat)} YoY`)
  if (bearList.length < 3 && dma200 > 0) bearList.push(`P/E ${fmtNum(pe, 1)}x; ${price >= dma200 ? 'above' : 'below'} 200-DMA (${fmtRs(dma200, 0)})`)

  const conflictNote = str(thesis.conflict_note, '').replace(/\bdii\b/gi, 'DII').replace(/\bfii\b/gi, 'FII')
  const mlNote = str(thesis.ml_note, '')
  const r1Val = num(kl.conf_res_1), s1Val = num(kl.conf_sup_1), s2Val = num(kl.conf_sup_2)
  const changeView = r1Val != null && s1Val != null
    ? `Reclaim of ${fmtRs(r1Val)} (R1) would improve the trend; loss of ${fmtRs(s1Val)} (S1)${s2Val != null ? ` opens ${fmtRs(s2Val)}` : ' weakens support'}.`
    : ''
  const watchNote = (promoterDelta != null && promoterDelta < 0 && yoyPat != null && yoyPat < 0)
    ? 'Watch promoter selling and margin recovery.'
    : 'Monitor ownership flows and earnings delivery.'
  const takeaways = [
    `Price momentum score ${Math.round(priceScore)}/100, ${dma200 > 0 ? (price >= dma200 ? 'above' : 'below') : 'vs'} 200-DMA${dma200 > 0 ? ` at ${fmtRs(dma200, 0)}` : ''}`,
    promoterDelta != null && diiDelta != null
      ? `Ownership divergence: DII ${fmtPp(diiDelta, 2)} vs promoter ${fmtPp(promoterDelta, 2)} in ${latestShQuarter}`
      : `Shareholding: promoter ${fmtNum(sh.promoter_pct, 2)}% · FII ${fmtNum(sh.fii_pct, 2)}%`,
    pe != null
      ? `TTM earnings ${yoyPat != null ? `${fmtPct(yoyPat)} YoY` : 'trend'}; P/E ${fmtNum(pe, 1)}x on trailing EPS`
      : `Valuation score ${valScore.toFixed(1)}/100 · ${valLabel}`,
  ]

  // KPI strips
  const kpiTop = [
    { label: 'Market Cap', value: mcap != null ? `₹${fmtInt(mcap)} Cr` : '--', sub: capCat ? `${capCat} cap` : 'NSE', tone: '' },
    { label: 'P/E (TTM)', value: pe != null ? `${fmtNum(pe, 2)}x` : '--', sub: fun.eps_ttm != null ? `TTM EPS ${fmtRs(fun.eps_ttm, 2)}` : 'Price / TTM EPS', tone: '' },
    { label: 'ROE', value: roe != null ? `${fmtNum(roe, 2)}%` : '--', sub: 'TTM PAT / equity', tone: '' },
    { label: 'ROCE', value: roce != null ? `${fmtNum(roce, 2)}%` : '--', sub: 'TTM EBIT / CE', tone: '' },
    { label: 'OPM', value: opm != null ? `${fmtNum(opm, 2)}%` : '--', sub: 'Operating margin', tone: '' },
    { label: 'Book Value', value: bvps != null ? fmtRs(bvps, 2) : '--', sub: 'Per share', tone: '' },
    { label: 'Revenue TTM', value: revTtm != null ? `₹${fmtInt(revTtm)} Cr` : '--', sub: yoyRev != null ? `${fmtPct(yoyRev)} YoY` : 'TTM', tone: yoyRev != null ? (yoyRev >= 0 ? 'up' : 'dn') : '' },
    { label: 'Profit TTM', value: patTtm != null ? `₹${fmtInt(patTtm)} Cr` : '--', sub: yoyPat != null ? `${fmtPct(yoyPat)} YoY` : 'TTM', tone: yoyPat != null ? (yoyPat >= 0 ? 'up' : 'dn') : '' },
  ]
  const kpiPage2 = [
    { label: 'Market Cap', value: mcap != null ? `₹${fmtInt(mcap)} Cr` : '--', sub: capCat ? `${capCat} cap · NSE` : 'NSE', tone: '' },
    { label: 'P/E (TTM)', value: pe != null ? `${fmtNum(pe, 2)}x` : '--', sub: 'Price / TTM EPS adj.', tone: '' },
    { label: 'ROE', value: roe != null ? `${fmtNum(roe, 2)}%` : '--', sub: 'PAT / period equity', tone: '' },
    { label: 'ROCE', value: roce != null ? `${fmtNum(roce, 2)}%` : '--', sub: 'EBIT / capital employed', tone: '' },
    { label: 'OPM', value: opm != null ? `${fmtNum(opm, 2)}%` : '--', sub: 'Operating margin', tone: '' },
    { label: 'Book Value', value: bvps != null ? fmtRs(bvps, 2) : '--', sub: 'Per share', tone: '' },
    { label: 'Revenue TTM', value: revTtm != null ? `₹${fmtInt(revTtm)} Cr` : '--', sub: yoyRev != null ? `${fmtPct(yoyRev)} YoY` : 'TTM', tone: yoyRev != null ? (yoyRev >= 0 ? 'up' : 'dn') : '' },
    { label: 'Profit TTM', value: patTtm != null ? `₹${fmtInt(patTtm)} Cr` : '--', sub: yoyPat != null ? `${fmtPct(yoyPat)} YoY` : 'TTM', tone: yoyPat != null ? (yoyPat >= 0 ? 'up' : 'dn') : '' },
  ]

  // Technical stats
  const rsi = num(tec.rsi), macdHist = num(tec.macd_hist), macdLine = num(tec.macd_line), macdSignal = num(tec.macd_signal)
  const adx = num(tec.adx), adxPlus = num(tec.adx_plus_di), adxMinus = num(tec.adx_minus_di)
  const atr = num(tec.atr_14), atrPct = num(tec.atr_pct), vol20 = num(tec.vol_20d_avg), volRatio = num(priceData.vol_ratio)
  const macdBearish = (macdHist ?? 0) < 0 || (macdLine != null && macdSignal != null && macdLine < macdSignal)

  // Fundamentals / valuation extras
  const qHist = (
    Array.isArray(d.quarterly_history) ? d.quarterly_history
      : Array.isArray(d.quarterly_results) ? d.quarterly_results : []
  ) as Record<string, unknown>[]
  const ttmRows = (Array.isArray(d.quarterly_results) ? d.quarterly_results : []) as Record<string, unknown>[]
  const ttmLabels = ttmRows.map(r => str(r.window_label)).filter(Boolean)
  const ttmRange = ttmLabels.length > 1 ? `${ttmLabels[ttmLabels.length - 1]}–${ttmLabels[0]}` : (ttmLabels[0] ?? '')
  const qtrRevGrowth = num(fun.qtr_sales_growth_pct) ?? num(fun.qtr_revenue_growth_pct)
  const qtrPatGrowth = num(fun.qtr_profit_growth_pct)
  const salesCagr = num(fun.sales_growth_3y_pct)
  const epsTtm = num(fun.eps_ttm)
  const netMargin = num(fun.net_margin_pct)
  const pbRatio = num(fun.pb_ratio)
  const valTone = valuationTone(valScore)
  const valColor = toneColor(valTone)

  // Trade plan distances
  const entryLow = num(kl.entry_zone_low), entryHigh = num(kl.entry_zone_high)
  const stopLoss = num(kl.stop_loss), target1 = num(kl.target_1atr), target2 = num(kl.target_2atr)
  const r2Val = num(kl.conf_res_2)
  const pctFrom = (v: number | null) => (v != null && price > 0 ? ((v - price) / price) * 100 : null)
  const entryWidth = entryLow != null && entryHigh != null && price > 0 ? ((entryHigh - entryLow) / price) * 100 : null
  const r1tags = str(kl.conf_res_1_tags).split('|').filter(Boolean).map(t => t.trim().replace(/\s+DMA/i, '-DMA')).join(' · ')
  const s1tags = str(kl.conf_sup_1_tags).split('|').filter(Boolean).map(t => t.trim().replace(/\s+DMA/i, '-DMA')).join(' · ')

  // Corporate actions summary
  const caDivCount = num(caSummary.DIVIDEND) ?? caActions.filter(a => str(a.action_type).toUpperCase() === 'DIVIDEND').length
  const caOther = Object.entries(caSummary)
    .filter(([k, v]) => k !== 'DIVIDEND' && k !== 'total_dividend_rs' && num(v) != null && n0(v) > 0)
    .map(([k, v]) => `${fmtInt(v)} ${k.toLowerCase()}${n0(v) > 1 ? 's' : ''}`)
  const caTotalDiv = num(caSummary.total_dividend_rs) ?? caActions.reduce((s, a) => s + (str(a.action_type).toUpperCase() === 'DIVIDEND' ? n0(a.dividend_rs) : 0), 0)
  const caBits: string[] = []
  if (caActions.length > 0) {
    if (caDivCount > 0) caBits.push(`${caDivCount} dividend${caDivCount > 1 ? 's' : ''}`)
    caBits.push(...caOther)
    if (caTotalDiv > 0) caBits.push(`total ${fmtRs(caTotalDiv, 2)}/share`)
    const lastEx = str(caActions[0].ex_date)
    if (lastEx) caBits.push(`last ex-date ${lastEx}`)
  }
  const caSub = caBits.length > 0 ? caBits.join(' · ') : 'No corporate actions in the last 12 months'

  // Announcements
  const annLabel = (t: string) => ({ PRESS_RELEASE: 'Press Release', REGULATORY: 'Regulatory', MANAGEMENT_CHANGE: 'Mgmt Change', OTHER: 'Other' }[t] ?? titleCase(t))
  const annDot = (t: string) => (t === 'PRESS_RELEASE' ? 'dot-blue' : t === 'REGULATORY' ? 'dot-amber' : t === 'MANAGEMENT_CHANGE' ? 'dot-purple' : 'dot-slate')

  // Price history last 30 sessions
  const startIdx = Math.max(0, bars.length - 30)
  const priceRows = bars.slice(startIdx).map((b, i) => {
    const globalIdx = startIdx + i
    const prev = globalIdx > 0 ? bars[globalIdx - 1] : null
    const prevClose = prev ? n0(prev.close) : 0
    const close = n0(b.close)
    const chg = prevClose > 0 ? ((close - prevClose) / prevClose) * 100 : null
    return {
      date: dateShort(b.time), open: n0(b.open), high: n0(b.high), low: n0(b.low), close, volume: n0(b.volume), chg,
    }
  }).reverse()

  // Kundli / astro helpers
  const planetNames = ['Sun', 'Moon', 'Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Rahu', 'Ketu']
  const fhMeta: Record<string, { label: string }> = {
    '2H': { label: '2nd · Wealth / Balance Sheet' },
    '5H': { label: '5th · Speculation / R&D' },
    '8H': { label: '8th · Volatility / M&A' },
    '10H': { label: '10th · Mgmt / Reputation' },
    '11H': { label: '11th · Revenue / Profits' },
  }
  const fhStrengthClass = (s: string) => {
    const low = s.toLowerCase()
    if (low === 'strong') return 'strong'
    if (low.includes('moderate')) return 'mod'
    return 'weak'
  }
  const fhStrengthLabel = (s: string) => titleCase(s.replace(/-/g, ' '))
  const kd = kundli?.current_dasha
  const dashaCards = kd ? [
    { label: 'Mahadasha', entry: kd.mahadasha },
    { label: 'Antardasha', entry: kd.antardasha },
    { label: 'Pratyantar', entry: kd.pratyantardasha },
  ] : []
  const timeline = (kd?.all_mahadashas ?? []).slice(0, 4).map(m => {
    const nowYear = new Date().getFullYear()
    const startYear = Number(dateShort(m.start_date).slice(0, 4))
    const endYear = Number(dateShort(m.end_date).slice(0, 4))
    return {
      planet: m.planet, start: dateShort(m.start_date).slice(0, 4), end: dateShort(m.end_date).slice(0, 4),
      active: startYear <= nowYear && nowYear <= endYear,
    }
  })
  const astTiles = [
    { label: 'Primary Planet', value: str(ast.primary_planet, '--') },
    { label: 'Heuristic', value: str(ast.astro_action, '--') },
    { label: 'Score', value: num(ast.astro_score) != null ? `${n0(ast.astro_score) >= 0 ? '+' : ''}${Math.round(n0(ast.astro_score))}` : '--' },
    { label: 'Planet Sign', value: str(ast.planet_sign, '--') },
    { label: 'Planet State', value: str(ast.planet_state, '--') },
    { label: 'Retrograde', value: ast.planet_retrograde ? 'Yes' : 'No' },
    { label: 'Moon Phase', value: titleCase(str(ast.moon_phase, '--')) },
    { label: 'Eclipse', value: ast.eclipse_active ? 'Active' : 'None' },
  ]
  const astReason = str(ast.astro_reason)
  const astBoundary = str(ast.boundary_note)
  const gannLines = gann ? Object.entries(gann.planetary_lines ?? {}).slice(0, 7) : []
  const solarCycles = gann?.time_cycles?.fixed_future_dates
    ? Object.entries(gann.time_cycles.fixed_future_dates).map(([k, v]) => `${k} ${v}`).join(' · ')
    : ''
  const ttmBasis = str(fun.ttm_basis, 'Consolidated')
  const pageDate = generatedDate

  return (
    <div style={{ background: TOOLBAR.bg, minHeight: '100%' }}>
      <style>{reportCss}</style>
      {toolbar}
      <div id="report-printable" className="report-root">

        {/* ══════════════════════ PAGE 1 ══════════════════════ */}
        <section className="page">
          <div className="topbar">
            <div className="brand">
              <div className="brand-mark">CF</div>
              <div>
                <div className="brand-name">CAPITAL FLOW INTELLIGENCE</div>
                <div className="brand-sub">Equity Research &nbsp;·&nbsp; India</div>
              </div>
            </div>
            <div className="topmeta">
              Equity Intelligence Report &nbsp;|&nbsp; <b>{symbol}</b> &nbsp;|&nbsp; {pageDate}<br />
              Data as of <b>{dataDate}</b> &nbsp;·&nbsp; {ttmBasis} &nbsp;·&nbsp; INR
            </div>
          </div>
          <div className="hero">
            <div className="hero-left">
              <div className="eyebrow">India &nbsp;·&nbsp; {titleCase(sector)}{capCat ? ` · ${capCat} Cap` : ''}</div>
              <div className="ticker">{symbol || '--'}</div>
              <div className="company">{company}{isin ? ` · NSE: ${symbol} · ISIN ${isin}` : ` · NSE: ${symbol}`}</div>
              <div className="price-row">
                <span className="price">{fmtRs(price, 2)}</span>
                <span className="price-chg" style={{ color: chgAbs >= 0 ? 'var(--green)' : 'var(--red)' }}>
                  {chgAbs >= 0 ? '+' : '−'}{fmtNum(Math.abs(chgAbs), 2)} &nbsp;{fmtPct(chgPct)} <span style={{ color: 'var(--muted)', fontWeight: 400, fontSize: 10.5 }}>1D</span>
                </span>
              </div>
              <div className="rating-line">
                {trendSignal && <span className="tag tag-red">{titleCase(trendSignal)}</span>}
                <span className="tag tag-blue">{titleCase(sector)}</span>
                {astroAction && <span className="tag tag-purple">{astroAction}</span>}
                {consensusLabel && <span className="tag">Consensus {consensusLabel}{consensusScore != null ? ` ${Math.round(consensusScore)}` : ''}</span>}
              </div>
              <div className="range52">
                <div className="range52-labels">
                  <span>52W Low <b>{fmtRs(low52)}</b></span>
                  <span className="range52-cmp">CMP <b>{fmtRs(price)}</b></span>
                  <span>52W High <b>{fmtRs(high52)}</b></span>
                </div>
                <div className="range52-track">
                  <div className="range52-fill" style={{ width: `${pos52}%` }} />
                  <div className="range52-pin" style={{ left: `${pos52}%` }} />
                </div>
                <div className="range52-foot">
                  <span>{proxLow != null ? `${fmtPct(proxLow)} above 52W low` : `${pos52.toFixed(1)}% of 52W range`}</span>
                  <span>{proxHigh != null ? `${fmtPct(proxHigh)} from 52W high` : ''}</span>
                </div>
              </div>
            </div>
            <div className="hero-right">
              <div>
                <div className="eyebrow">Investment Summary</div>
                <div className="verdict-row">
                  <div>
                    <div className="verdict">{verdict}</div>
                    <div className="verdict-sub">{confidence} confidence · Multi-factor view</div>
                  </div>
                  <div className="score-big">
                    <div className="n">{fmtNum(bullRunScore, 1)}<span style={{ fontSize: 10, color: '#A9BECE' }}> /100</span></div>
                    <div className="d">Bull Run Score</div>
                  </div>
                </div>
                {dominantFactor && <div className="hero-factor">{dominantFactor}</div>}
              </div>
              <ul className="takeaways">
                {takeaways.map((t, i) => <li key={i}>{t}</li>)}
              </ul>
              <div className="hero-tech">
                <span>RSI <b>{rsi != null ? fmtNum(rsi, 1) : '--'}</b> {titleCase(str(tec.rsi_signal, ''))}</span>
                <span>MACD <b>{macdHist != null ? fmtNum(macdHist, 2) : '--'}</b></span>
                <span>ADX <b>{adx != null ? fmtNum(adx, 1) : '--'}</b> {titleCase(str(tec.adx_strength, '').replace(/_/g, ' '))}</span>
              </div>
            </div>
          </div>
          <div className="kpi-strip">
            {kpiTop.map(k => (
              <div className="kpi" key={k.label}>
                <div className="kpi-label">{k.label}</div>
                <div className="kpi-val">{k.value}</div>
                <div className={`kpi-sub ${k.tone}`}>{k.sub}</div>
              </div>
            ))}
          </div>
          <div className="card chart-card">
            <div className="chart-head">
              <div>
                <div className="chart-title">Price action &amp; technical structure</div>
                <div className="chart-sub">Daily candlesticks · 130 sessions · moving averages, volume and pivot confluence bands</div>
              </div>
              <div className="legend">
                <span className="leg"><span className="sw" style={{ background: '#2F6B57' }} />Up</span>
                <span className="leg"><span className="sw" style={{ background: '#B23A32' }} />Down</span>
                <span className="leg"><span className="sw" style={{ background: '#2C5F8A' }} />20 DMA</span>
                <span className="leg"><span className="sw" style={{ background: '#B07A2A' }} />50 DMA</span>
                <span className="leg"><span className="sw" style={{ background: '#6A5A9A' }} />200 DMA</span>
                <span className="leg"><span className="sw" style={{ background: '#B23A32' }} />R1</span>
                <span className="leg"><span className="sw" style={{ background: '#2F6B57' }} />S1</span>
              </div>
            </div>
            <PriceChart bars={bars} keyLevels={kl} />
            <div className="chart-foot">
              <div className="cstat"><div className="l">RSI (14)</div><div className="v">{rsi != null ? fmtNum(rsi, 1) : '--'} <small>{str(tec.rsi_signal, '').toUpperCase()}</small></div><div className="s">14-day relative strength</div></div>
              <div className="cstat"><div className="l">MACD</div><div className={`v ${macdBearish ? 'dn' : 'up'}`}>{macdHist != null ? fmtNum(macdHist, 2) : '--'} <small>{macdBearish ? 'BEARISH' : 'BULLISH'}</small></div><div className="s">Line {macdLine != null ? fmtNum(macdLine, 2) : '--'} · Signal {macdSignal != null ? fmtNum(macdSignal, 2) : '--'}</div></div>
              <div className="cstat"><div className="l">ADX (14)</div><div className="v">{adx != null ? fmtNum(adx, 1) : '--'} <small>{str(tec.adx_strength, '').replace(/_/g, ' ').toUpperCase()}</small></div><div className="s">+DI {adxPlus != null ? fmtNum(adxPlus, 1) : '--'} · −DI {adxMinus != null ? fmtNum(adxMinus, 1) : '--'}</div></div>
              <div className="cstat"><div className="l">ATR (14)</div><div className="v">{fmtRs(atr, 2)} <small>{atrPct != null ? `${fmtNum(atrPct, 2)}%` : ''}</small></div><div className="s">Daily volatility</div></div>
              <div className="cstat"><div className="l">Avg Volume (20D)</div><div className="v">{fmtVol(vol20)}</div><div className="s">{volRatio != null ? `Volume ratio ${fmtNum(volRatio, 2)}×` : '20-day average'}</div></div>
              <div className="cstat"><div className="l">52W Range</div><div className="v">{fmtRs(low52, 0)}–{fmtRs(high52, 0)}</div><div className="s">{proxHigh != null ? `${fmtPct(proxHigh)} from 52W high` : ''}</div></div>
            </div>
          </div>
          <div className="bottom-grid">
            <div className="card panel">
              <div className="panel-head"><span className="panel-title">Intelligence scorecard</span><span className="panel-note">0–100 scale · model outputs</span></div>
              <div className="scores-wrap">
                {scoreItems.map(item => (
                  <div className="score-cell" key={item.label}>
                    <div className="score-row"><span className="score-label">{item.label}</span><span className="score-val">{Math.round(item.value)}</span></div>
                    <div className="score-bar"><div className={`score-fill fill-${item.tone}`} style={{ width: `${Math.max(2, Math.min(100, item.value))}%` }} /></div>
                    <div className="score-desc"><span>{item.desc}</span><span>{item.sub}</span></div>
                  </div>
                ))}
              </div>
            </div>
            <div className="card panel thesis">
              <div className="panel-head" style={{ borderBottomColor: '#E6D7BC' }}><span className="panel-title">Investment thesis</span><span className="panel-note">Model synthesis</span></div>
              <div className="thesis-top">
                <span className="thesis-verdict">{verdict}</span>
                <span className="thesis-score">Bull Run <b>{fmtNum(bullRunScore, 1)}</b> / 100</span>
                {dominantFactor && <span className="thesis-factor">{dominantFactor}</span>}
              </div>
              <div className="thesis-cols">
                <div className="thesis-col bull">
                  <h4>Bull case</h4>
                  <ul>{(bullList.length ? bullList : ['No bullish signals available']).slice(0, 3).map((s, i) => <li key={i}>{s}</li>)}</ul>
                </div>
                <div className="thesis-col bear">
                  <h4>Bear case</h4>
                  <ul>{(bearList.length ? bearList : ['No bearish signals available']).slice(0, 3).map((s, i) => <li key={i}>{s}</li>)}</ul>
                </div>
              </div>
              {conflictNote && <div className="conflict">{conflictNote}</div>}
              {changeView && <div className="change-view"><b>What would change our view:</b> {changeView} {watchNote}</div>}
              <div className="thesis-note">{mlNote ? <>{mlNote} · </> : ''}<b>Confidence:</b> {confidence}.</div>
            </div>
          </div>
          <div className="footer">
            <div><b>CAPITAL FLOW INTELLIGENCE</b> &nbsp;·&nbsp; Equity Intelligence Report &nbsp;·&nbsp; For informational purposes only; not investment advice.</div>
            <div className="page-num">{symbol} · {pageDate} · 01 / 04</div>
          </div>
        </section>

        {/* ══════════════════════ PAGE 2 ══════════════════════ */}
        <section className="page">
          <div className="topbar">
            <div className="brand">
              <div className="brand-mark">CF</div>
              <div><div className="brand-name">{symbol}</div><div className="brand-sub">{company} &nbsp;·&nbsp; Trading levels, financials &amp; ownership</div></div>
            </div>
            <div className="topmeta">Price <b>{fmtRs(price)}</b> &nbsp;{fmtPct(chgPct)} &nbsp;|&nbsp; Data <b>{dateShort(lastBar?.time ?? fun.price_date ?? d.as_of_date)}</b></div>
          </div>

          <div className="sec-head"><span className="exhibit">Exhibit 3</span><span className="sec-title">Trading levels &amp; risk map</span><span className="sec-sub">Pivot confluence and ATR-based trade plan</span></div>
          <div className="two sec-block">
            <div className="card risk-left">
              <RangeMap kl={kl} price={price} />
              <div className="trade-note">
                {r1tags && <span><b>R1 confluence:</b> {r1tags}</span>}
                {s1tags && <span><b>S1 confluence:</b> {s1tags}</span>}
              </div>
            </div>
            <div className="card risk-right">
              <div className="trade-list">
                <div className="trade-row tr-blue">
                  <div><div className="trade-l">Entry zone</div><div className="trade-sub">{entryLow != null && entryHigh != null && price >= entryLow && price <= entryHigh ? 'CMP inside band' : 'CMP outside band'}{entryWidth != null ? ` · ${fmtNum(entryWidth, 1)}% width` : ''}</div></div>
                  <div className="trade-v">{entryLow != null && entryHigh != null ? `${fmtRs(entryLow, 0)} – ${fmtRs(entryHigh, 0)}` : '--'}</div>
                </div>
                <div className="trade-row tr-red">
                  <div><div className="trade-l">Stop loss</div><div className="trade-sub">{fmtPct(pctFrom(stopLoss))} from CMP{s1Val != null && stopLoss != null && stopLoss < s1Val ? ' · below S1' : ''}</div></div>
                  <div className="trade-v">{fmtRs(stopLoss)}</div>
                </div>
                <div className="trade-row tr-green">
                  <div><div className="trade-l">Target 1 · 1 ATR</div><div className="trade-sub">{fmtPct(pctFrom(target1))}{target1 != null && r1Val != null ? ` · ${target1 < r1Val ? 'below' : 'above'} R1` : ''}</div></div>
                  <div className="trade-v">{fmtRs(target1)}</div>
                </div>
                <div className="trade-row tr-green">
                  <div><div className="trade-l">Target 2 · 2 ATR</div><div className="trade-sub">{fmtPct(pctFrom(target2))}{target2 != null && r1Val != null ? ` · ${target2 > r1Val ? 'above' : 'below'} R1` : ''}</div></div>
                  <div className="trade-v">{fmtRs(target2)}</div>
                </div>
              </div>
              <div className="trade-note">
                <span><b>ATR (14):</b> {fmtRs(atr, 2)}{atrPct != null ? ` (${fmtNum(atrPct, 2)}%)` : ''}</span>
                <span><b>R1:</b> {fmtRs(r1Val)}{pctFrom(r1Val) != null ? ` (${fmtPct(pctFrom(r1Val))})` : ''}</span>
                <span><b>R2:</b> {fmtRs(r2Val)}{pctFrom(r2Val) != null ? ` (${fmtPct(pctFrom(r2Val))})` : ''}</span>
                <span><b>S2:</b> {fmtRs(s2Val)}{pctFrom(s2Val) != null ? ` (${fmtPct(pctFrom(s2Val))})` : ''}</span>
              </div>
            </div>
          </div>

          <div className="sec-head"><span className="exhibit">Exhibit 4</span><span className="sec-title">Financial performance &amp; valuation</span><span className="sec-sub">{ttmBasis} · TTM as of {dateLong(fun.as_of_date ?? fun.extended_as_of_date)}</span></div>
          <div className="kpi-grid">
            {kpiPage2.map(k => (
              <div className="kpi" key={`p2-${k.label}`}>
                <div className="kpi-label">{k.label}</div>
                <div className="kpi-val">{k.value}</div>
                <div className={`kpi-sub ${k.tone}`}>{k.sub}</div>
              </div>
            ))}
          </div>
          <div className="fund-grid sec-block">
            <div className="card earn-card">
              <div className="panel-head" style={{ marginBottom: 3 }}>
                <span className="panel-title" style={{ fontSize: 8.8 }}>Quarterly trend</span>
                <span className="panel-note">{Math.min(qHist.length, 8)} quarters · {ttmBasis.toLowerCase()}</span>
              </div>
              <EarningsChart quarters={qHist} />
              <div className="earn-legend">
                <span><i className="sw" style={{ background: '#2C5F8A' }} />Revenue (₹ Cr)</span>
                <span><i className="sw" style={{ background: '#C9D6E3' }} />Earlier revenue</span>
                <span><i className="ln" />Attributable PAT (₹ Cr)</span>
              </div>
            </div>
            <div className="card val-card">
              <div className="val-head">
                <div>
                  <div className="eyebrow">Valuation score</div>
                  <div className="val-score">{fmtNum(valScore, 1)}<span> / 100</span></div>
                </div>
                <div className="val-label" style={{ color: valColor }}>{valLabel}</div>
              </div>
              <div className="val-track">
                <div className="val-z1" /><div className="val-z2" /><div className="val-z3" />
                <div className="val-pin" style={{ left: `${Math.min(100, Math.max(0, valScore))}%` }} />
              </div>
              <div className="val-scale"><span>0 · Weak / expensive</span><span>50 · Fair</span><span>100 · Strong / cheap</span></div>
              <div className="val-facts">
                <div className="vfact"><span>Qtr revenue growth</span><b className={qtrRevGrowth != null ? (qtrRevGrowth >= 0 ? 'up' : 'dn') : ''}>{fmtPct(qtrRevGrowth)}</b></div>
                <div className="vfact"><span>Qtr PAT growth</span><b className={qtrPatGrowth != null ? (qtrPatGrowth >= 0 ? 'up' : 'dn') : ''}>{fmtPct(qtrPatGrowth)}</b></div>
                <div className="vfact"><span>Sales CAGR</span><b className={salesCagr != null ? (salesCagr >= 0 ? 'up' : 'dn') : ''}>{fmtPct(salesCagr)}</b></div>
                <div className="vfact"><span>TTM EPS</span><b>{fmtRs(epsTtm)}</b></div>
                <div className="vfact"><span>Net margin</span><b>{netMargin != null ? `${fmtNum(netMargin, 2)}%` : '--'}</b></div>
                <div className="vfact"><span>P/B ratio</span><b>{pbRatio != null ? `${fmtNum(pbRatio, 2)}x` : '--'}</b></div>
              </div>
              <div className="basis-note">{ttmRange ? `TTM periods ${ttmRange} contiguous · ${ttmBasis}. ` : ''}Valuation multiples are on a TTM basis; peer screens may use different normalization.</div>
            </div>
          </div>

          <div className="sec-head"><span className="exhibit">Exhibit 5</span><span className="sec-title">Ownership &amp; governance</span><span className="sec-sub">Shareholding {latestShQuarter} · management signals</span></div>
          <div className="two-wide sec-block">
            <div className="card own-card">
              <div className="stack">
                {shItems.map(it => <div key={it.key} style={{ width: `${(it.value / stackSum) * 100}%`, background: it.color }} />)}
              </div>
              <div className="sh-legend">
                {shItems.map(it => (
                  <div className="sh-item" key={it.key}>
                    <div className="sh-top"><span className="dot" style={{ background: it.color }} /><span className="sh-name">{it.label}</span></div>
                    <div className="sh-figure">
                      <span className="sh-pct">{fmtNum(it.value, 2)}%</span>
                      {it.delta != null && Math.abs(it.delta) > 0.0001
                        ? <span className={it.delta > 0 ? 'up' : 'dn'}>{it.delta > 0 ? '+' : ''}{fmtNum(it.delta, 2)}pp</span>
                        : <span className="muted">—</span>}
                    </div>
                  </div>
                ))}
              </div>
              {htList.length > 0 ? (
                <table className="mini">
                  <thead><tr><th>Quarter</th><th>Promoter %</th><th>FII %</th><th>DII %</th><th>Public %</th><th>FII Δ pp</th></tr></thead>
                  <tbody>
                    {htList.slice(-8).map((h, i) => {
                      const fiiDelta = num(h.fii_delta)
                      return (
                        <tr key={i}>
                          <td className="strong">{str(h.period)}</td>
                          <td className="num">{fmtNum(h.promoter_pct, 2)}</td>
                          <td className="num">{fmtNum(h.fii_pct, 2)}</td>
                          <td className="num">{fmtNum(h.dii_pct, 2)}</td>
                          <td className="num">{fmtNum(h.public_pct, 2)}</td>
                          <td className="num">
                            {fiiDelta == null ? <span className="muted">--</span> : Math.abs(fiiDelta) < 0.005 ? <span className="muted">0.00</span> : <span className={fiiDelta > 0 ? 'up' : 'dn'}>{fiiDelta > 0 ? '+' : ''}{fmtNum(fiiDelta, 2)}</span>}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              ) : <div className="basis-note">No holding trend data available.</div>}
            </div>
            <div className="card mgmt-card">
              <div className="mgmt-list">
                <div className="mgmt-item">
                  <div className="mgmt-line"><span className="mgmt-k">Holding signal · <b style={{ color: 'var(--amber)' }}>{str(mgt.holding_signal, '--')}</b></span><span className="mgmt-v">{fmtNum(mgt.holding_score, 1)} / 100</span></div>
                  <div className="mgmt-bar"><div style={{ width: `${Math.min(100, Math.max(0, fieldNum(mgt, 'holding_score')))}%`, background: 'var(--amber)' }} /></div>
                </div>
                <div className="mgmt-item">
                  <div className="mgmt-line"><span className="mgmt-k">Management score · <b style={{ color: 'var(--blue)' }}>{str(mgt.management_label, '--').toUpperCase()}</b></span><span className="mgmt-v">{fmtNum(mgt.management_score, 1)} / 100</span></div>
                  <div className="mgmt-bar"><div style={{ width: `${Math.min(100, Math.max(0, fieldNum(mgt, 'management_score')))}%`, background: 'var(--blue)' }} /></div>
                </div>
                <div className="mgmt-item">
                  <div className="mgmt-line"><span className="mgmt-k">Announcement score</span><span className="mgmt-v">{fmtNum(mgt.announcement_score, 1)} / 100</span></div>
                  <div className="mgmt-bar"><div style={{ width: `${Math.min(100, Math.max(0, fieldNum(mgt, 'announcement_score')))}%`, background: 'var(--green)' }} /></div>
                </div>
              </div>
              <div className="mgmt-extra">
                <span>Consensus <b>{consensusLabel || '--'}{consensusScore != null ? ` ${fmtNum(consensusScore, 1)}` : ''}</b></span>
                <span>Corp. confidence <b>{str(corpConfidence.confidence_label, '--').toUpperCase()}{corpConfidence.confidence_score_12m != null ? ` ${fmtNum(corpConfidence.confidence_score_12m, 1)}` : ''}</b></span>
              </div>
              {str(agm.key_decision) && (
                <div className="agm-box">
                  <div className="agm-title">Last AGM / Board Decision{agm.date ? ` · ${dateLong(agm.date)}` : ''}</div>
                  <div className="agm-text">{str(agm.key_decision).slice(0, 220)}</div>
                  <div className="agm-meta">
                    {agm.governance_risk ? <span className="tag" style={{ color: agm.governance_risk === 'LOW' ? 'var(--green)' : agm.governance_risk === 'HIGH' ? 'var(--red)' : 'var(--amber)', borderColor: agm.governance_risk === 'LOW' ? '#C5D9CF' : agm.governance_risk === 'HIGH' ? '#E7C4C1' : '#E2CFAD' }}>Governance {String(agm.governance_risk)}</span> : null}
                    {agm.governance_score != null ? <span className="tag" style={{ color: 'var(--green)', borderColor: '#C5D9CF' }}>Score {fmtInt(agm.governance_score)}/100</span> : null}
                    {agm.dividend_signal ? <span className="tag">Dividend signal {String(agm.dividend_signal).toLowerCase()}</span> : null}
                  </div>
                </div>
              )}
            </div>
          </div>

          <div className="card ca-card">
            <div className="sec-head" style={{ marginBottom: 4 }}>
              <span className="exhibit">Exhibit 6</span>
              <span className="sec-title" style={{ fontSize: 11.4 }}>Corporate actions · last 12 months</span>
              <span className="sec-sub">{caSub}</span>
            </div>
            {caActions.length > 0 ? (
              <table className="data">
                <thead><tr><th>Ex-date</th><th>Type</th><th>Detail</th><th>Record date</th><th className="num">Per share</th></tr></thead>
                <tbody>
                  {caActions.map((a, i) => (
                    <tr key={i}>
                      <td className="mono">{str(a.ex_date, '--')}</td>
                      <td>{titleCase(str(a.action_type, '--'))}</td>
                      <td className="strong">{str(a.subject, '--')}</td>
                      <td className="mono muted">{str(a.rec_date, '--')}</td>
                      <td className="num strong">{a.dividend_rs != null ? fmtRs(a.dividend_rs) : '--'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : <div className="basis-note">No corporate actions in the last 12 months.</div>}
          </div>

          <div className="footer">
            <div><b>CAPITAL FLOW INTELLIGENCE</b> &nbsp;·&nbsp; Levels are mechanical confluence zones; not a recommendation. Verify before trading.</div>
            <div className="page-num">{symbol} · {pageDate} · 02 / 04</div>
          </div>
        </section>

        {/* ══════════════════════ PAGE 3 ══════════════════════ */}
        <section className="page">
          <div className="topbar">
            <div className="brand">
              <div className="brand-mark">CF</div>
              <div><div className="brand-name">{symbol}</div><div className="brand-sub">Corporate &amp; market activity &nbsp;·&nbsp; Announcements and price history</div></div>
            </div>
            <div className="topmeta">Data as of <b>{dataDate}</b> &nbsp;|&nbsp; Latest 30 sessions</div>
          </div>
          <div className="sec-head"><span className="exhibit">Exhibit 7</span><span className="sec-title">Recent NSE announcements</span><span className="sec-sub">{anns.length} unique items · deduplicated by NSE seq_id</span></div>
          <div className="card ann-card">
            {anns.length > 0 ? anns.map((a, i) => {
              const typ = str(a.announcement_type).toUpperCase()
              return (
                <div className="ann-row" key={i}>
                  <span className="ann-date">{str(a.date, '--')}</span>
                  <span className="ann-type"><i className={`dot ${annDot(typ)}`} />{annLabel(typ)}</span>
                  <span className="ann-title">{str(a.title, '--')}</span>
                </div>
              )
            }) : <div className="basis-note">No recent announcements available.</div>}
          </div>
          <div className="sec-head"><span className="exhibit">Exhibit 8</span><span className="sec-title">Price history · last 30 sessions</span><span className="sec-sub">NSE EOD bhavcopy · unadjusted · change vs previous close</span></div>
          <div className="card price-card">
            {priceRows.length > 0 ? (
              <table className="data price-table">
                <thead><tr><th>Date</th><th className="num">Open</th><th className="num">High</th><th className="num">Low</th><th className="num">Close</th><th className="num">Volume</th><th className="num">Change</th></tr></thead>
                <tbody>
                  {priceRows.map((r, i) => (
                    <tr key={`${r.date}-${i}`}>
                      <td className="mono muted">{r.date}</td>
                      <td className="num">{fmtNum(r.open, 2)}</td>
                      <td className="num muted">{fmtNum(r.high, 2)}</td>
                      <td className="num muted">{fmtNum(r.low, 2)}</td>
                      <td className={`num strong ${r.close >= r.open ? 'up' : 'dn'}`}>{fmtNum(r.close, 2)}</td>
                      <td className="num muted">{fmtVol(r.volume)}</td>
                      <td className="num"><span className={r.chg != null && r.chg >= 0 ? 'up strong' : 'dn strong'}>{fmtPct(r.chg)}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : <div className="basis-note">Price history unavailable.</div>}
          </div>
          <div className="footer">
            <div><b>CAPITAL FLOW INTELLIGENCE</b> &nbsp;·&nbsp; Announcements and corporate actions are sourced from NSE filings.</div>
            <div className="page-num">{symbol} · {pageDate} · 03 / 04</div>
          </div>
        </section>

        {/* ══════════════════════ PAGE 4 ══════════════════════ */}
        <section className="page">
          <div className="topbar">
            <div className="brand">
              <div className="brand-mark">CF</div>
              <div><div className="brand-name">{symbol}</div><div className="brand-sub">Heuristic &amp; astro context &nbsp;·&nbsp; Appendix</div></div>
            </div>
            <div className="topmeta">Computed <b>{kundli?.computed_date ? dateLong(kundli.computed_date) : pageDate}</b> &nbsp;|&nbsp; Non-actionable heuristic appendix</div>
          </div>
          <div className="heur-banner"><b>Heuristic layer:</b> Astrology and Gann models are included as contextual, non-actionable signals. They are not validated financial advice and should be cross-checked against price, technical and fundamental evidence.</div>

          <div className="k-grid">
            <div className="card k-card">
              <div className="panel-head" style={{ marginBottom: 5 }}><span className="panel-title" style={{ fontSize: 9 }}>Vedic Kundli</span><span className="panel-note">Natal chart · IPO {dateShort(kundli?.entity?.inception_date)}</span></div>
              {kundli ? (
                <>
                  <div className="k-meta">
                    <div className="k-meta-item"><div className="l">Lagna</div><div className="v">{kundli.lagna.sign} {fmtNum(kundli.lagna.degree, 1)}°</div><div className="s">Lord {kundli.lagna.lord}</div></div>
                    <div className="k-meta-item"><div className="l">Astro score</div><div className="v">{kundli.astro_score >= 0 ? '+' : ''}{Math.round(kundli.astro_score)}</div><div className="s">{kundli.astro_action_label ?? kundli.astro_action}</div></div>
                    <div className="k-meta-item"><div className="l">Active yogas</div><div className="v" style={{ fontSize: 9.8 }}>{(kundli.yogas ?? []).map(y => y.name).join(' · ') || '—'}</div><div className="s">Natal chart</div></div>
                  </div>
                  <div className="dasha-grid">
                    {dashaCards.map((dc) => (
                      <div className="dasha-item" key={dc.label}>
                        <div className="dasha-label">{dc.label}</div>
                        <div className="dasha-planet">{dc.entry.planet}</div>
                        <div className="dasha-sub">to {dc.entry.end_date}</div>
                      </div>
                    ))}
                  </div>
                  {timeline.length > 0 && (
                    <div className="timeline">
                      {timeline.map(t => (
                        <div className={`tl-item ${t.active ? 'active' : ''}`} key={t.planet}><b>{t.planet}</b>{t.start} – {t.end}</div>
                      ))}
                    </div>
                  )}
                  <div className="k-footnote">Kundli score blends natal placements with current dasha and transits; refreshed for {kundli.computed_date ? dateLong(kundli.computed_date) : pageDate}.</div>
                </>
              ) : <div className="basis-note">Kundli data unavailable.</div>}
            </div>
            <div className="card k-card">
              <div className="panel-head" style={{ marginBottom: 5 }}><span className="panel-title" style={{ fontSize: 9 }}>Daily astro signal</span><span className="panel-note">{titleCase(sector)} sector · {pageDate}</span></div>
              {Object.keys(ast).length > 0 ? (
                <>
                  <div className="astro-grid">
                    {astTiles.map(t => <div className="astro-cell" key={t.label}><div className="astro-label">{t.label}</div><div className="astro-val">{t.value}</div></div>)}
                  </div>
                  {astReason && <div className="astro-reason">{astReason}</div>}
                  {astBoundary && <div className="astro-reason"><b>{astBoundary}</b></div>}
                </>
              ) : <div className="basis-note">Daily astro signal unavailable.</div>}
            </div>
          </div>

          <div className="kv-row" style={{ marginBottom: 5 }}>
            <div>
              <div className="sec-head"><span className="exhibit">Exhibit 9</span><span className="sec-title" style={{ fontSize: 11 }}>Planetary positions</span><span className="sec-sub">9 planets · sidereal Lahiri</span></div>
              <div className="card k-card" style={{ padding: '5px 9px 6px' }}>
                {kundli ? (
                  <table className="data k-table">
                    <thead><tr><th>Planet</th><th>Sign</th><th className="num">Deg</th><th className="num">House</th><th>Nakshatra</th><th className="num">Pada</th><th>Dignity</th><th className="num">R</th></tr></thead>
                    <tbody>
                      {planetNames.map(name => {
                        const p = kundli.planets?.[name]
                        if (!p) return null
                        return (
                          <tr key={name}>
                            <td className="strong">{name}</td>
                            <td>{p.sign}</td>
                            <td className="num">{fmtNum(p.degree, 1)}°</td>
                            <td className="num">H{p.house}</td>
                            <td>{p.nakshatra}</td>
                            <td className="num">{p.pada}</td>
                            <td>{titleCase(p.dignity)}</td>
                            <td className="num">{p.retrograde ? 'R' : '—'}</td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                ) : <div className="basis-note">Planetary positions unavailable.</div>}
              </div>
            </div>
            <div>
              <div className="sec-head"><span className="exhibit">Exhibit 10</span><span className="sec-title" style={{ fontSize: 11 }}>Financial houses</span><span className="sec-sub">Strength map</span></div>
              <div className="card k-card" style={{ padding: '5px 9px 5px' }}>
                {kundli ? Object.keys(fhMeta).map(key => {
                  const h = kundli.financial_houses?.[key]
                  if (!h) return null
                  const cls = fhStrengthClass(h.strength)
                  const occ = (h.occupants ?? []).join(', ')
                  return (
                    <div className="house" key={key}>
                      <div className={`house-rule rule-${cls}`} />
                      <div className="house-main">
                        <div className="house-head"><span>{fhMeta[key].label}</span><span className={`house-strength hs-${cls}`}>{fhStrengthLabel(h.strength)}</span></div>
                        <div className="house-meta">{h.sign} · Lord {h.lord} in H{h.lord_house}{occ ? ` · ${occ}` : ''}</div>
                        <div className="house-desc">{h.signification}</div>
                      </div>
                    </div>
                  )
                }) : <div className="basis-note">Financial houses unavailable.</div>}
              </div>
            </div>
          </div>

          <div className="kv-row">
            <div>
              <div className="sec-head"><span className="exhibit">Exhibit 11</span><span className="sec-title" style={{ fontSize: 11 }}>Gann analysis</span><span className="sec-sub">Square of 9 · CMP {fmtRs(price)}</span></div>
              <div className="card k-card" style={{ padding: '7px 10px 6px' }}>
                {gann ? (
                  <>
                    <div className="gann-top">
                      <span>Price degree <b>{fmtNum(gann.square_of_9?.current_degree, 1)}°</b></span>
                      <span>Nearest cardinal <b>{gann.square_of_9?.nearest_angle ?? '--'}</b></span>
                      <span>Key R1 <b style={{ color: 'var(--red)' }}>{fmtRs(gann.gann_levels?.key_r1)}</b></span>
                      <span>Key S1 <b style={{ color: 'var(--green)' }}>{fmtRs(gann.gann_levels?.key_s1)}</b></span>
                    </div>
                    <div className="gann-levels">
                      <div className="gann-col"><h5>Resistance</h5><div className="gann-list">{(gann.gann_levels?.resistance ?? []).slice(0, 5).map(v => <span className="gann-pill r" key={`r-${v}`}>{fmtRs(v)}</span>)}</div></div>
                      <div className="gann-col"><h5>Support</h5><div className="gann-list">{(gann.gann_levels?.support ?? []).slice(0, 5).map(v => <span className="gann-pill s" key={`s-${v}`}>{fmtRs(v)}</span>)}</div></div>
                    </div>
                    <div className="eyebrow" style={{ fontSize: 7, marginTop: 4 }}>Planetary price lines</div>
                    <div className="pl-grid">
                      {gannLines.map(([planet, pl]) => (
                        <div className="pl-row" key={planet}><span>{planet}</span><span className="mono muted">{fmtNum(pl.longitude, 1)}°</span><span className="mono strong">{fmtRs(pl.base_price, 1)}</span></div>
                      ))}
                    </div>
                    {solarCycles && <div className="solar-note">Solar time cycles: {solarCycles}</div>}
                  </>
                ) : <div className="basis-note">Gann analysis unavailable.</div>}
              </div>
            </div>
            <div>
              <div className="sec-head"><span className="exhibit">Exhibit 12</span><span className="sec-title" style={{ fontSize: 11 }}>Vedic interpretation</span><span className="sec-sub">Heuristic synthesis</span></div>
              <div className="card k-card" style={{ padding: '7px 10px 6px' }}>
                {interp ? (
                  <>
                    <div style={{ display: 'flex', alignItems: 'baseline', gap: 7, marginBottom: 3 }}>
                      <span className="tag tag-purple">{interp.signal || interp.signal_label || 'Heuristic'}</span>
                      <span className="mono strong" style={{ fontSize: 10 }}>Score {interp.astro_score >= 0 ? '+' : ''}{Math.round(interp.astro_score)}</span>
                    </div>
                    {(interp.bullish_factors?.length ?? 0) > 0 && (
                      <div className="iv-block">
                        <div className="iv-label">Bullish factors</div>
                        <ul className="iv-list bull">{(interp.bullish_factors ?? []).map((f, i) => <li key={i}>{f}</li>)}</ul>
                      </div>
                    )}
                    {(interp.bearish_factors?.length ?? 0) > 0 && (
                      <div className="iv-block">
                        <div className="iv-label bear">Bearish factors</div>
                        <ul className="iv-list bear">{(interp.bearish_factors ?? []).map((f, i) => <li key={i}>{f}</li>)}</ul>
                      </div>
                    )}
                    <div className="iv-note">
                      Kundli score ({kundli ? `${kundli.astro_score >= 0 ? '+' : ''}${Math.round(kundli.astro_score)}` : '--'}) blends the natal chart with current dasha and transits (refreshed daily) · Astro Signal ({num(ast.astro_score) != null ? `${n0(ast.astro_score) >= 0 ? '+' : ''}${Math.round(n0(ast.astro_score))}` : '--'}) is today's sector reading. Both are heuristic layers only.
                    </div>
                  </>
                ) : <div className="basis-note">Vedic interpretation unavailable.</div>}
              </div>
            </div>
          </div>

          <div className="card method-card">
            <div className="method-col">
              <div className="eyebrow">Sources &amp; methodology</div>
              <div className="method-text">Market data: NSE EOD bhavcopy and adjusted price history. Fundamentals and shareholding: NSE Integrated Filing XBRL and shareholding-pattern filings. Corporate actions and announcements: NSE. Cross-check: Screener.in (consolidated). Model outputs reflect the platform's current rule-based and ML models.</div>
            </div>
            <div className="method-col">
              <div className="eyebrow">Definitions &amp; basis</div>
              <div className="method-text">TTM = four contiguous consolidated quarters{ttmRange ? ` (${ttmRange})` : ''}{ttmBasis ? `, ${ttmBasis}` : ''}. ROE = TTM attributable PAT / period equity; ROCE = TTM EBIT / capital employed; P/E = price / TTM EPS; valuation score 0–100. Vedic and Gann sections are non-actionable heuristic context.</div>
            </div>
          </div>
          <div className="footer" style={{ marginTop: 7 }}>
            <div><b>DISCLOSURE</b> &nbsp;·&nbsp; This report is for informational purposes only and does not constitute financial, investment or trading advice. Astrology and Gann modules are heuristics, not validated predictors. Verify all data independently.</div>
            <div className="page-num">{symbol} · {pageDate} · 04 / 04</div>
          </div>
        </section>
      </div>
    </div>
  )
}
