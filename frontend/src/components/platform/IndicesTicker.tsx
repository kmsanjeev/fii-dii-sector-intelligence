import { useEffect, useRef } from 'react'
import { useQuery } from '@tanstack/react-query'
import { fetchIndicesTicker, type IndexTick } from '../../api/client'
import { useNseLiveSessionOpen } from '../../utils/marketHours'

// Short display names for the ticker
const SHORT: Record<string, string> = {
  'NIFTY 50':          'NIFTY 50',
  'NIFTY BANK':        'NIFTYBANK',
  'NIFTY IT':          'NIFTY IT',
  'NIFTY PHARMA':      'NIFTYPHA',
  'NIFTY AUTO':        'NIFTYAUTO',
  'NIFTY FMCG':        'NIFTYFMCG',
  'NIFTY REALTY':      'NIFTYRLT',
  'NIFTY METAL':       'NIFTYMETAL',
  'NIFTY MIDCAP 150':  'MIDCAP150',
  'NIFTY SMALLCAP 100':'SMLCAP100',
  'NIFTY NEXT 50':     'NEXT50',
  'NIFTY INFRASTRUCTURE': 'NIFTYINFRA',
  'NIFTY MIDCAP 50':   'MIDCAP50',
}

const LIVE_COLOR = '#22D35E'
const DOWN_COLOR = '#F44B4B'
const STALE_COLOR = '#F5A623'

function formatLevel(value: number): string {
  return value.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function TickItem({ t, mode, stale }: { t: IndexTick; mode: 'live' | 'static'; stale: boolean }) {
  const hasLive = mode === 'live'
    && typeof t.live_price === 'number'
    && typeof t.live_change_pct === 'number'
  const chg = hasLive ? (t.live_change_pct as number) : t.ret_30d
  const pos = chg >= 0
  const color = pos ? LIVE_COLOR : DOWN_COLOR
  const level = hasLive ? formatLevel(t.live_price as number) : null
  const pointChange = hasLive && typeof t.live_change === 'number'
    ? `${t.live_change >= 0 ? '+' : ''}${t.live_change.toFixed(2)}`
    : null
  const title = hasLive
    ? [
        `${t.name} live ${level}`,
        `${pointChange} (${chg >= 0 ? '+' : ''}${chg.toFixed(2)}%)`,
        t.live_prev_close != null ? `Prev close ${formatLevel(t.live_prev_close)}` : null,
        stale ? 'stale quote' : null,
        t.live_timestamp || null,
        t.live_source || null,
      ].filter(Boolean).join(' · ')
    : `${t.name} 30D return ${chg >= 0 ? '+' : ''}${chg.toFixed(2)}%`

  return (
    <span title={title} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '0 20px', borderRight: '1px solid #1A2540' }}>
      <span style={{ color: '#B0C4D8', fontSize: 11, fontWeight: 600, letterSpacing: 0.3 }}>
        {SHORT[t.name] ?? t.name}
      </span>
      {hasLive && (
        <span style={{ fontSize: 11, fontWeight: 700, color: '#E6F0FA', fontVariantNumeric: 'tabular-nums' }}>
          {level}
        </span>
      )}
      <span style={{ fontSize: 11, fontWeight: 700, color, fontVariantNumeric: 'tabular-nums' }}>
        {pos ? '+' : ''}{chg.toFixed(2)}%
      </span>
    </span>
  )
}

export function IndicesTicker() {
  const sessionOpen = useNseLiveSessionOpen()
  const { data, refetch } = useQuery({
    queryKey: ['indices-ticker'],
    queryFn: fetchIndicesTicker,
    staleTime: sessionOpen ? 500 : 4 * 60_000,
    refetchIntervalInBackground: true,
    refetchInterval: query => {
      const payload = query.state.data
      if (sessionOpen || payload?.market_open) {
        return Math.max(1, payload?.refresh_seconds ?? 1) * 1000
      }
      return 5 * 60_000
    },
  })

  // When the live session opens while the app is already open, refresh immediately.
  const wasOpen = useRef(sessionOpen)
  useEffect(() => {
    if (sessionOpen && !wasOpen.current) void refetch()
    wasOpen.current = sessionOpen
  }, [sessionOpen, refetch])

  const items: IndexTick[] = data?.indices ?? []
  if (items.length === 0) return null

  const mode: 'live' | 'static' = data?.mode === 'live' ? 'live' : 'static'
  const stale = Boolean(data?.stale)
  const badgeSubLabel = mode === 'live' ? (stale ? 'STALE' : 'LIVE') : '30D'
  const badgeSubColor = mode === 'live' ? (stale ? STALE_COLOR : LIVE_COLOR) : '#5E738A'
  const containerTitle = mode === 'live'
    ? [
        'Live NSE index quotes',
        data?.as_of ? `as of ${data.as_of}` : null,
        data?.fetched_at_ist ? `fetched ${data.fetched_at_ist}` : null,
        stale ? 'stale — last fetched live quotes' : null,
        data?.warnings?.length ? data.warnings.join(' ') : null,
      ].filter(Boolean).join(' · ')
    : [
        'NSE index 30D returns',
        data?.warnings?.length ? data.warnings.join(' ') : null,
      ].filter(Boolean).join(' · ')

  // Duplicate for seamless loop
  const doubled = [...items, ...items]

  return (
    <div
      title={containerTitle}
      style={{
        overflow: 'hidden',
        background: '#08101E',
        borderBottom: '1px solid #1A2540',
        height: 30,
        display: 'flex',
        alignItems: 'center',
      }}
    >
      <div style={{
        color: LIVE_COLOR, fontSize: 10, fontWeight: 800, letterSpacing: 2.5,
        padding: '0 14px', flexShrink: 0, borderRight: '1px solid #1A2540',
        height: '100%', display: 'flex', alignItems: 'center', gap: 6, background: '#0D1A2E',
      }}>
        <span>NSE</span>
        <span style={{ fontSize: 8, letterSpacing: 1.2, color: badgeSubColor, fontWeight: 800 }}>
          {badgeSubLabel}
        </span>
      </div>
      <div style={{ flex: 1, overflow: 'hidden', position: 'relative' }}>
        <div className="ticker-inner">
          {doubled.map((t, i) => (
            <TickItem key={`${t.name}-${i}`} t={t} mode={mode} stale={stale} />
          ))}
        </div>
      </div>
    </div>
  )
}
