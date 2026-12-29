import { useEffect, useState, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { T, FS, FW, CARD_HDR, FIELD_LBL } from '../../styles/tokens'
import { fetchRsiCrossStatus, type RsiCrossStatus, type SuspectDrop } from '../../api/rsiCross'

export const RC = {
  bg: T.bg,
  panel: T.panel,
  cell: T.cell,
  hover: T.hover,
  border: T.border,
  borderHi: T.borderHi,
  h1: T.h1,
  text: T.text,
  sub: T.textSub,
  muted: T.muted,
  dim: T.dim,
  green: T.green,
  red: T.red,
  amber: T.amber,
  blue: T.blue,
  teal: T.teal,
  purple: T.purple,
}

export const LABEL: React.CSSProperties = { ...FIELD_LBL }
export const CARD_TITLE: React.CSSProperties = { ...CARD_HDR }

export function isEquityMarketOpen(now: Date = new Date()): boolean {
  // IST is UTC+05:30 with no DST; shift epoch and read UTC fields.
  const ist = new Date(now.getTime() + 330 * 60_000)
  const day = ist.getUTCDay()
  const minutes = ist.getUTCHours() * 60 + ist.getUTCMinutes()
  return day >= 1 && day <= 5 && minutes >= 9 * 60 && minutes <= 15 * 60 + 45
}

export function useEquityMarketOpen(): boolean {
  const [open, setOpen] = useState(() => isEquityMarketOpen())
  useEffect(() => {
    const timer = window.setInterval(() => setOpen(isEquityMarketOpen()), 30_000)
    return () => window.clearInterval(timer)
  }, [])
  return open
}

export function fmtNum(v: number | null | undefined, decimals = 2): string {
  if (v == null || Number.isNaN(Number(v))) return '—'
  return Number(v).toLocaleString('en-IN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })
}

export function fmtPct(v: number | null | undefined, decimals = 2): string {
  if (v == null || Number.isNaN(Number(v))) return '—'
  const n = Number(v)
  return `${n >= 0 ? '+' : ''}${n.toFixed(decimals)}%`
}

export function fmtVol(v: number | null | undefined): string {
  if (v == null || Number.isNaN(Number(v))) return '—'
  const n = Number(v)
  if (n >= 1e7) return `${(n / 1e7).toFixed(2)}Cr`
  if (n >= 1e5) return `${(n / 1e5).toFixed(2)}L`
  if (n >= 1e3) return `${(n / 1e3).toFixed(1)}K`
  return n.toFixed(0)
}

export function changeColor(v: number | null | undefined): string {
  if (v == null) return RC.muted
  if (v > 0) return RC.green
  if (v < 0) return RC.red
  return RC.sub
}

export function signalColor(signalKey: string | null | undefined): string {
  if (signalKey === 'cross_up' || signalKey === 'above_ma') return RC.green
  if (signalKey === 'cross_dn' || signalKey === 'below_ma') return RC.red
  return RC.muted
}

export function ageText(bars: number | null | undefined): string {
  if (bars == null) return ''
  if (bars === 0) return 'today'
  return `${bars} bar${bars === 1 ? '' : 's'} ago`
}

export function suspectMap(status: RsiCrossStatus | undefined): Map<string, SuspectDrop[]> {
  const map = new Map<string, SuspectDrop[]>()
  for (const item of status?.suspect_drops ?? []) {
    const key = String(item.symbol || '').toUpperCase()
    const list = map.get(key) ?? []
    list.push(item)
    map.set(key, list)
  }
  return map
}

export function suspectTitle(drops: SuspectDrop[] | undefined): string {
  if (!drops?.length) return ''
  return `Possible unadjusted corporate action:\n${drops
    .map(d => `${d.date}: ${d.return_pct.toFixed(1)}% (prev ${d.prev_close} → ${d.close})`)
    .join('\n')}`
}

export function savedSummary(queryString: string, fallbackTimeframe = '1D'): string {
  const params = new URLSearchParams((queryString || '').replace(/^\?/, ''))
  const source = params.get('source') === 'futures' ? 'futures' : 'cash'
  const timeframe = source === 'cash' ? '1D' : (params.get('timeframe') || fallbackTimeframe || '1D')
  const parts: string[] = [source === 'futures' ? `Futures EOD${timeframe === '1W' ? ' · Weekly' : ''}` : 'Live cash']
  const signal = params.get('signal')
  const trend = params.get('trend')
  if (signal && signal !== 'all') parts.push({
    cross_up: 'Crossed up', cross_dn: 'Crossed down', above_ma: 'RSI above MA', below_ma: 'RSI below MA',
  }[signal] || signal)
  else if (trend && trend !== 'all') parts.push(trend === 'above' ? 'RSI above MA' : 'RSI below MA')
  const sector = params.get('sector')
  if (sector) parts.push(sector)
  const rsiMin = params.get('rsi_min')
  const rsiMax = params.get('rsi_max')
  if (rsiMin && rsiMax) parts.push(`RSI ${rsiMin}–${rsiMax}`)
  else if (rsiMax) parts.push(`RSI ≤ ${rsiMax}`)
  else if (rsiMin) parts.push(`RSI ≥ ${rsiMin}`)
  const q = params.get('q')
  if (q) parts.push(`“${q}”`)
  return parts.join(' · ')
}

export function Card({
  title, right, children, style, bodyStyle, accent,
}: {
  title?: ReactNode
  right?: ReactNode
  children: ReactNode
  style?: React.CSSProperties
  bodyStyle?: React.CSSProperties
  accent?: string
}) {
  return (
    <div style={{
      background: RC.panel, border: `1px solid ${RC.border}`, borderRadius: 8, overflow: 'hidden',
      borderTop: accent ? `2px solid ${accent}` : undefined, ...style,
    }}>
      {(title || right) && (
        <div style={{ ...CARD_TITLE, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
          <span>{title}</span>
          {right}
        </div>
      )}
      <div style={{ padding: 14, ...bodyStyle }}>{children}</div>
    </div>
  )
}

export function Pill({ label, color, title }: { label: ReactNode; color: string; title?: string }) {
  return (
    <span title={title} style={{
      display: 'inline-flex', alignItems: 'center', gap: 4,
      fontSize: 10, fontWeight: FW.bold, padding: '2px 7px', borderRadius: 10,
      background: color + '1F', color, border: `1px solid ${color}45`, letterSpacing: 0.3, whiteSpace: 'nowrap',
    }}>{label}</span>
  )
}

export function RsiCrossHeader() {
  const location = useLocation()
  const { data: status } = useQuery({
    queryKey: ['rsi-cross-status'],
    queryFn: fetchRsiCrossStatus,
    staleTime: 60_000,
  })
  const tabs = [
    { to: '/rsi-cross', label: 'Market Desk', active: location.pathname === '/rsi-cross' },
    { to: '/rsi-cross/screener', label: 'Screener', active: location.pathname.startsWith('/rsi-cross/screener') },
  ]
  const regime = status?.nifty?.regime ?? 'Unavailable'
  const regimeColor = regime.includes('Above') ? RC.green : regime.includes('Below') ? RC.red : RC.muted
  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap',
      background: RC.panel, border: `1px solid ${RC.border}`, borderRadius: 8,
      padding: '9px 14px', marginBottom: 12,
    }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
        <span style={{ fontSize: 15, fontWeight: 900, letterSpacing: 1.4, color: RC.green, fontFamily: 'monospace' }}>RSI CROSS</span>
        <span style={{ fontSize: 10, color: RC.dim }}>RSI(14) vs SMA(14) · NSE F&amp;O stock futures</span>
      </div>
      <div style={{ display: 'flex', gap: 4 }}>
        {tabs.map(tab => (
          <Link key={tab.to} to={tab.to} style={{
            textDecoration: 'none', padding: '4px 11px', borderRadius: 4, fontSize: 11, fontWeight: FW.bold,
            border: `1px solid ${tab.active ? RC.green : RC.border}`,
            background: tab.active ? RC.green + '18' : 'transparent',
            color: tab.active ? RC.green : RC.sub,
          }}>{tab.label}</Link>
        ))}
      </div>
      <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', fontSize: 10, color: RC.sub }}>
        {status?.loaded === false && <Pill label="DB NOT BUILT" color={RC.amber} title={status.last_error ?? ''} />}
        {status?.latest_date && <span>EOD <span style={{ color: RC.text, fontFamily: 'monospace' }}>{status.latest_date}</span></span>}
        <Pill
          label={`NIFTY ${regime.toUpperCase()}`}
          color={regimeColor}
          title={status?.nifty?.close != null ? `Nifty close ${status.nifty.close} · SMA200 ${status.nifty.sma200 ?? '—'} · ${status.nifty.date ?? ''}` : ''}
        />
        {status?.suspect_drops && status.suspect_drops.length > 0 && (
          <Pill label={`⚠ ${status.suspect_drops.length} DATA FLAGS`} color={RC.amber} title="Possible unadjusted corporate actions — see warning banner" />
        )}
      </div>
    </div>
  )
}

export function WarningBanner({ status }: { status?: RsiCrossStatus }) {
  const [open, setOpen] = useState(false)
  if (!status || (!status.warnings?.length && !status.suspect_drops?.length)) return null
  const suspectCount = status.suspect_drops?.length ?? 0
  const headline = suspectCount > 0
    ? `${suspectCount} symbol(s) have single-day futures drops ≤ -25% after corporate-action adjustment — possible unadjusted splits/bonus/demergers.`
    : status.warnings[0]
  return (
    <div style={{
      border: `1px solid ${RC.amber}55`, background: RC.amber + '0D', borderRadius: 8,
      padding: '8px 12px', marginBottom: 12, fontSize: 11, color: RC.sub,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <span style={{ color: RC.amber, fontWeight: 800 }}>⚠ DATA QUALITY</span>
        <span style={{ color: RC.text }}>{headline}</span>
        <span style={{ color: RC.muted, fontSize: 10 }}>Signals for flagged symbols may be distorted until platform corporate actions are refreshed; not auto-adjusted.</span>
        <button onClick={() => setOpen(v => !v)} style={{
          marginLeft: 'auto', padding: '2px 9px', borderRadius: 4, fontSize: 10, cursor: 'pointer',
          border: `1px solid ${RC.amber}55`, background: 'transparent', color: RC.amber,
        }}>{open ? 'Hide details' : 'Details'}</button>
      </div>
      {open && (
        <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 5 }}>
          {status.warnings.map((w, i) => (
            <div key={i} style={{ fontSize: 10, color: RC.muted, lineHeight: 1.45 }}>{w}</div>
          ))}
          {suspectCount > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, marginTop: 2 }}>
              {status.suspect_drops.map((d, i) => (
                <span key={`${d.symbol}-${d.date}-${i}`} title={`prev ${d.prev_close} → ${d.close}`} style={{
                  fontSize: 10, fontFamily: 'monospace', padding: '1px 6px', borderRadius: 3,
                  border: `1px solid ${RC.amber}40`, color: RC.amber, background: RC.amber + '0D',
                }}>
                  {d.symbol} {d.date} {d.return_pct.toFixed(1)}%
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export function LoadingBox({ label = 'Loading…' }: { label?: string }) {
  return <div style={{ padding: 28, textAlign: 'center', color: RC.muted, fontSize: 12 }}>{label}</div>
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div style={{ padding: 18, borderRadius: 8, border: `1px solid ${RC.red}55`, background: RC.red + '0D', color: RC.sub, fontSize: 12 }}>
      <div style={{ color: RC.red, fontWeight: 700, marginBottom: 4 }}>RSI Cross request failed</div>
      <div>{message}</div>
      {onRetry && (
        <button onClick={onRetry} style={{
          marginTop: 10, padding: '4px 12px', borderRadius: 4, cursor: 'pointer',
          border: `1px solid ${RC.red}`, background: 'transparent', color: RC.red, fontSize: 11,
        }}>Retry</button>
      )}
    </div>
  )
}

export function inputStyle(extra?: React.CSSProperties): React.CSSProperties {
  return {
    background: RC.cell, border: `1px solid ${RC.border}`, borderRadius: 4,
    color: RC.text, padding: '5px 8px', fontSize: 11, outline: 'none',
    fontFamily: 'inherit', ...extra,
  }
}

export function buttonStyle(active = false, color: string = RC.green, extra?: React.CSSProperties): React.CSSProperties {
  return {
    padding: '4px 10px', borderRadius: 4, fontSize: 10, cursor: 'pointer',
    border: `1px solid ${active ? color : RC.border}`,
    background: active ? color + '22' : 'transparent',
    color: active ? color : RC.sub, fontWeight: active ? 700 : 400,
    ...extra,
  }
}

export function tableHeaderButtonStyle(active: boolean): React.CSSProperties {
  return {
    background: 'none', border: 'none', padding: 0, cursor: 'pointer',
    fontSize: FS.caption, fontWeight: FW.heavy, letterSpacing: 0.6, textTransform: 'uppercase',
    color: active ? RC.green : RC.muted, whiteSpace: 'nowrap',
  }
}
