import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  fetchRsiCrossCashPulse, fetchRsiCrossDashboard, fetchRsiCrossScreens, fetchRsiCrossStatus,
  lookupRsiCrossSymbol, type RsiRow,
} from '../../api/rsiCross'
import {
  Card, ErrorBox, LoadingBox, Pill, RC, RsiCrossHeader, WarningBanner,
  ageText, changeColor, fmtNum, fmtPct, fmtVol, inputStyle, savedSummary, signalColor, suspectMap, suspectTitle,
  useEquityMarketOpen,
} from './shared'

const VIEW_TABS = [
  { key: 'daily_up', label: 'Daily up', tone: RC.green },
  { key: 'daily_down', label: 'Daily down', tone: RC.red },
  { key: 'weekly_up', label: 'Weekly up', tone: RC.green },
  { key: 'weekly_down', label: 'Weekly down', tone: RC.red },
]

function RibbonTile({
  label, value, sub, color, active, onClick, to,
}: {
  label: string
  value: number
  sub: string
  color: string
  active?: boolean
  onClick?: () => void
  to?: string
}) {
  const body = (
    <>
      <div style={{ fontSize: 10, fontWeight: 700, letterSpacing: 0.9, textTransform: 'uppercase', color: active ? color : RC.muted }}>{label}</div>
      <div style={{ fontSize: 24, fontWeight: 900, color, fontFamily: 'monospace', lineHeight: 1.15, marginTop: 2 }}>{value}</div>
      <div style={{ fontSize: 10, color: RC.dim }}>{sub}</div>
    </>
  )
  const style: React.CSSProperties = {
    flex: 1, minWidth: 120, textAlign: 'left', textDecoration: 'none', cursor: 'pointer',
    background: active ? color + '12' : RC.panel,
    border: `1px solid ${active ? color + '88' : RC.border}`, borderRadius: 8, padding: '9px 12px',
    display: 'block',
  }
  if (to) return <Link to={to} style={style}>{body}</Link>
  return <button type="button" onClick={onClick} style={style}>{body}</button>
}

function SignalTable({ rows, suspects }: {
  rows: RsiRow[]
  suspects: ReturnType<typeof suspectMap>
}) {
  const navigate = useNavigate()
  if (!rows.length) {
    return <div style={{ padding: 18, color: RC.muted, fontSize: 12, textAlign: 'center' }}>No signals in this view for the latest EOD session.</div>
  }
  const th = (label: string) => (
    <th style={{ textAlign: 'left', padding: '5px 7px', fontSize: 10, fontWeight: 800, letterSpacing: 0.8, color: RC.muted, whiteSpace: 'nowrap' }}>{label}</th>
  )
  return (
    <div style={{ overflowX: 'auto' }}>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
        <thead>
          <tr style={{ borderBottom: `1px solid ${RC.border}` }}>
            {th('Symbol')}{th('Sector')}{th('Close')}{th('Chg 1D')}{th('RSI')}{th('RSI-MA')}{th('Gap')}{th('Signal')}{th('OI · ΔOI%')}{th('Volume')}
          </tr>
        </thead>
        <tbody>
          {rows.map(row => {
            const drops = suspects.get(row.symbol)
            return (
              <tr
                key={`${row.timeframe}-${row.symbol}`}
                onClick={() => navigate(`/rsi-cross/symbol/${encodeURIComponent(row.slug)}`)}
                style={{ borderBottom: `1px solid ${RC.border}55`, cursor: 'pointer' }}
                onMouseEnter={e => (e.currentTarget.style.background = RC.hover)}
                onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
              >
                <td style={{ padding: '6px 7px', fontWeight: 800, fontFamily: 'monospace', color: RC.text, whiteSpace: 'nowrap' }}>
                  {row.symbol}
                  {drops?.length ? <span title={suspectTitle(drops)} style={{ color: RC.amber, marginLeft: 5 }}>⚠</span> : null}
                </td>
                <td style={{ padding: '6px 7px', color: RC.muted, whiteSpace: 'nowrap' }}>{row.sector}</td>
                <td style={{ padding: '6px 7px', fontFamily: 'monospace', color: RC.text }}>{fmtNum(row.close)}</td>
                <td style={{ padding: '6px 7px', fontFamily: 'monospace', color: changeColor(row.change_1d_pct) }}>{fmtPct(row.change_1d_pct)}</td>
                <td style={{ padding: '6px 7px', fontFamily: 'monospace', color: RC.text }}>{fmtNum(row.rsi)}</td>
                <td style={{ padding: '6px 7px', fontFamily: 'monospace', color: RC.muted }}>{fmtNum(row.rsi_ma)}</td>
                <td style={{ padding: '6px 7px', fontFamily: 'monospace', color: changeColor(row.rsi_gap) }}>{fmtNum(row.rsi_gap)}</td>
                <td style={{ padding: '6px 7px', whiteSpace: 'nowrap' }}>
                  <Pill label={row.signal} color={signalColor(row.signal_key)} title={row.bars_since_cross != null ? ageText(row.bars_since_cross) : ''} />
                  {row.bars_since_cross != null && <span style={{ marginLeft: 5, fontSize: 10, color: RC.dim }}>{ageText(row.bars_since_cross)}</span>}
                </td>
                <td style={{ padding: '6px 7px', fontFamily: 'monospace', whiteSpace: 'nowrap' }}>
                  <span style={{ color: RC.text }}>{fmtVol(row.oi)}</span>
                  {row.oi_roll ? (
                    <span title="Contract rolled — ΔOI% suppressed" style={{ marginLeft: 5, color: RC.amber, fontSize: 10 }}>roll</span>
                  ) : row.oi_change_pct != null ? (
                    <span style={{ marginLeft: 5, color: changeColor(row.oi_change_pct) }}>{fmtPct(row.oi_change_pct, 1)}</span>
                  ) : null}
                </td>
                <td style={{ padding: '6px 7px', fontFamily: 'monospace', color: RC.sub }}>{fmtVol(row.volume)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function BreadthBar({ label, above, below, abovePct }: { label: string; above: number; below: number; abovePct: number }) {
  return (
    <div style={{ marginBottom: 10 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, color: RC.sub, marginBottom: 3 }}>
        <span>{label}</span>
        <span style={{ fontFamily: 'monospace' }}>
          <span style={{ color: RC.green }}>{above} above</span>
          <span style={{ color: RC.dim }}> · </span>
          <span style={{ color: RC.red }}>{below} below</span>
        </span>
      </div>
      <div style={{ height: 6, borderRadius: 3, overflow: 'hidden', display: 'flex', background: RC.cell }}>
        <div style={{ width: `${abovePct}%`, background: RC.green }} />
        <div style={{ width: `${100 - abovePct}%`, background: RC.red }} />
      </div>
    </div>
  )
}

export function RsiCrossDashboardPage() {
  const navigate = useNavigate()
  const marketOpen = useEquityMarketOpen()
  const [view, setView] = useState('daily_up')
  const [query, setQuery] = useState('')
  const [lookupMsg, setLookupMsg] = useState('')
  const [lookupBusy, setLookupBusy] = useState(false)

  const statusQ = useQuery({ queryKey: ['rsi-cross-status'], queryFn: fetchRsiCrossStatus, staleTime: 60_000 })
  const dashQ = useQuery({
    queryKey: ['rsi-cross-dashboard', view],
    queryFn: () => fetchRsiCrossDashboard(view),
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
  })
  const pulseQ = useQuery({
    queryKey: ['rsi-cross-pulse', marketOpen],
    queryFn: fetchRsiCrossCashPulse,
    staleTime: 10_000,
    retry: 1,
    refetchInterval: marketOpen ? 20_000 : false,
  })
  const screensQ = useQuery({ queryKey: ['rsi-cross-screens'], queryFn: fetchRsiCrossScreens, staleTime: 30_000 })

  const status = statusQ.data ?? dashQ.data?.info
  const dash = dashQ.data
  const pulse = pulseQ.data
  const suspects = suspectMap(status)
  const screens = screensQ.data ?? []

  async function handleLookup(e: FormEvent) {
    e.preventDefault()
    const raw = query.trim()
    if (!raw) return
    setLookupBusy(true)
    setLookupMsg('')
    try {
      const result = await lookupRsiCrossSymbol(raw)
      if (result.found && result.slug) {
        navigate(`/rsi-cross/symbol/${encodeURIComponent(result.slug)}`)
      } else {
        setLookupMsg(`No F&O futures symbol matched “${raw}”.`)
      }
    } catch {
      setLookupMsg('Lookup failed — check the backend connection.')
    } finally {
      setLookupBusy(false)
    }
  }

  const daily = dash?.daily
  const weekly = dash?.weekly
  const tabs = dash?.tabs ?? []
  const viewSpec = dash?.view_spec
  const viewAllQuery = viewSpec
    ? `source=futures&timeframe=${viewSpec.timeframe}&signal=${viewSpec.signal}&sort=rsi&dir=${viewSpec.direction}`
    : 'source=futures&timeframe=1D'

  return (
    <div>
      <RsiCrossHeader />
      <WarningBanner status={status} />

      {statusQ.isLoading && !dash && <LoadingBox label="Loading RSI Cross status…" />}
      {statusQ.isError && (
        <ErrorBox
          message={(statusQ.error as Error)?.message ?? 'Unable to reach /api/rsi-cross/status'}
          onRetry={() => { statusQ.refetch() }}
        />
      )}
      {status && !status.loaded && (
        <ErrorBox
          message={status.last_error ?? 'RSI Cross DuckDB is not built yet. Run the RSI Cross builder or the Data pipeline.'}
          onRetry={() => { statusQ.refetch(); dashQ.refetch() }}
        />
      )}

      {status?.loaded && (
        <>
          {/* Context strip */}
          <Card style={{ marginBottom: 12 }} bodyStyle={{ padding: '8px 12px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 16, flexWrap: 'wrap', fontSize: 11, color: RC.sub }}>
              <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <span style={{ color: RC.muted, fontSize: 10, fontWeight: 700, letterSpacing: 0.8 }}>NSE CASH</span>
                {pulse ? (
                  <Pill label={pulse.status_text} color={pulse.market_open ? RC.green : RC.muted}
                    title={pulse.quote_time_display ? `Quote time ${pulse.quote_time_display}` : ''} />
                ) : pulseQ.isError ? <Pill label="UNAVAILABLE" color={RC.amber} /> : <span style={{ color: RC.dim }}>loading…</span>}
                {pulse?.live_symbols != null && pulse.live_symbols > 0 && (
                  <span style={{ color: RC.muted }}>{pulse.live_symbols} live</span>
                )}
              </span>
              <span>
                <span style={{ color: RC.muted, fontSize: 10 }}>LOADED </span>
                <span style={{ fontFamily: 'monospace', color: RC.text }}>{dash?.loaded_ist ?? '—'}</span>
              </span>
              <span>
                <span style={{ color: RC.muted, fontSize: 10 }}>NIFTY 50 </span>
                <span style={{ fontFamily: 'monospace', color: RC.text }}>{fmtNum(status.nifty?.close)}</span>
                <span style={{ color: status.nifty?.regime?.includes('Above') ? RC.green : status.nifty?.regime?.includes('Below') ? RC.red : RC.muted, marginLeft: 6 }}>
                  {status.nifty?.regime ?? 'Unavailable'}
                </span>
                <span style={{ color: RC.dim, marginLeft: 5 }}>as of {status.nifty?.date ?? status.latest_date ?? '—'}</span>
              </span>
              <form onSubmit={handleLookup} style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 5 }}>
                <input
                  value={query}
                  onChange={e => setQuery(e.target.value.toUpperCase())}
                  placeholder="Lookup symbol (e.g. RELIANCE, M&M)"
                  aria-label="Lookup symbol"
                  style={inputStyle({ width: 190, fontFamily: 'monospace', padding: '4px 8px' })}
                />
                <button type="submit" disabled={lookupBusy} style={{
                  padding: '4px 11px', borderRadius: 4, fontSize: 10, cursor: 'pointer', fontWeight: 700,
                  border: `1px solid ${RC.green}88`, background: RC.green + '18', color: RC.green,
                }}>{lookupBusy ? '…' : 'Go'}</button>
              </form>
              {lookupMsg && <span style={{ color: RC.amber, fontSize: 10 }}>{lookupMsg}</span>}
            </div>
          </Card>

          {dashQ.isLoading && !dash && <LoadingBox label="Loading market desk…" />}
          {dashQ.isError && (
            <ErrorBox message={(dashQ.error as Error)?.message ?? 'Dashboard request failed'} onRetry={() => dashQ.refetch()} />
          )}

          {dash && daily && weekly && (
            <>
              {/* 5-cell ribbon */}
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
                <RibbonTile label="Daily cross-ups" value={daily.cross_up} sub="1D · RSI crossed above MA"
                  color={RC.green} active={view === 'daily_up'} onClick={() => setView('daily_up')} />
                <RibbonTile label="Daily cross-downs" value={daily.cross_dn} sub="1D · RSI crossed below MA"
                  color={RC.red} active={view === 'daily_down'} onClick={() => setView('daily_down')} />
                <RibbonTile label="Weekly cross-ups" value={weekly.cross_up} sub="1W · RSI crossed above MA"
                  color={RC.green} active={view === 'weekly_up'} onClick={() => setView('weekly_up')} />
                <RibbonTile label="Weekly cross-downs" value={weekly.cross_dn} sub="1W · RSI crossed below MA"
                  color={RC.red} active={view === 'weekly_down'} onClick={() => setView('weekly_down')} />
                <RibbonTile label="Daily RSI < 30" value={daily.oversold} sub={`RSI > 70: ${daily.overbought}`}
                  color={RC.blue} to="/rsi-cross/screener?source=futures&timeframe=1D&rsi_max=30&sort=rsi&dir=asc" />
              </div>

              {/* Signals card */}
              <Card
                title={`Signals — ${dash.view_spec.label}`}
                style={{ marginBottom: 12 }}
                right={(
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span style={{ fontSize: 10, color: RC.dim }}>{dash.view_spec.order} · top {dash.signal_rows.length} of {dash.view_total}</span>
                    <Link to={`/rsi-cross/screener?${viewAllQuery}`} style={{ fontSize: 10, color: RC.green, textDecoration: 'none', fontWeight: 700 }}>
                      View all {dash.view_total} →
                    </Link>
                  </div>
                )}
                bodyStyle={{ padding: 0 }}
              >
                <div style={{ display: 'flex', gap: 3, padding: '8px 12px', borderBottom: `1px solid ${RC.border}`, flexWrap: 'wrap' }}>
                  {tabs.map(tab => {
                    const active = dash.view === tab.key
                    const meta = VIEW_TABS.find(t => t.key === tab.key)
                    const tone = meta?.tone ?? RC.green
                    return (
                      <button key={tab.key} type="button" onClick={() => setView(tab.key)} style={{
                        padding: '4px 10px', borderRadius: 4, fontSize: 10, cursor: 'pointer',
                        border: `1px solid ${active ? tone : RC.border}`,
                        background: active ? tone + '1F' : 'transparent',
                        color: active ? tone : RC.sub, fontWeight: active ? 700 : 400,
                      }}>
                        {tab.label} <span style={{ fontFamily: 'monospace', marginLeft: 3 }}>{tab.count}</span>
                      </button>
                    )
                  })}
                </div>
                <SignalTable rows={dash.signal_rows} suspects={suspects} />
              </Card>

              {/* Lower grid */}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(290px, 1fr))', gap: 12 }}>
                <Card title="Market breadth">
                  <BreadthBar label="Daily RSI vs SMA(14)" above={daily.above_ma} below={daily.below_ma} abovePct={dash.above_pct} />
                  <BreadthBar label="Weekly RSI vs SMA(14)" above={weekly.above_ma} below={weekly.below_ma} abovePct={dash.weekly_above_pct} />
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 6, marginTop: 12 }}>
                    {([
                      { key: 'oversold', label: 'RSI < 30', color: RC.blue },
                      { key: 'low', label: '30–50', color: RC.teal },
                      { key: 'high', label: '50–70', color: RC.amber },
                      { key: 'overbought', label: 'RSI > 70', color: RC.red },
                    ] as const).map(bucket => {
                      const count = dash.buckets[bucket.key]
                      const pct = daily.instruments ? (count / daily.instruments) * 100 : 0
                      return (
                        <div key={bucket.key} style={{ background: RC.cell, border: `1px solid ${RC.border}`, borderRadius: 6, padding: '7px 8px' }}>
                          <div style={{ fontSize: 10, color: RC.muted }}>{bucket.label}</div>
                          <div style={{ fontSize: 18, fontWeight: 800, color: bucket.color, fontFamily: 'monospace' }}>{count}</div>
                          <div style={{ height: 3, borderRadius: 2, background: RC.border, marginTop: 4 }}>
                            <div style={{ width: `${Math.min(100, pct)}%`, height: '100%', background: bucket.color, borderRadius: 2 }} />
                          </div>
                        </div>
                      )
                    })}
                  </div>
                  <div style={{ marginTop: 10, fontSize: 10, color: RC.dim }}>
                    Universe: {daily.instruments} active F&amp;O stock futures · {daily.latest_date ?? '—'}
                  </div>
                </Card>

                <Card
                  title="Live NSE cash pulse"
                  right={pulse ? (
                    <Pill label={pulse.status_text} color={pulse.market_open ? RC.green : RC.muted}
                      title={`Quote time ${pulse.quote_time_display || '—'}`} />
                  ) : undefined}
                >
                  {pulseQ.isLoading && !pulse && <LoadingBox label="Fetching live cash pulse from NSE MCP…" />}
                  {pulseQ.isError && !pulse && (
                    <div style={{ fontSize: 11, color: RC.sub }}>
                      <div style={{ color: RC.amber, fontWeight: 700, marginBottom: 4 }}>Live NSE cash pulse unavailable</div>
                      <div style={{ color: RC.muted, fontSize: 10 }}>{(pulseQ.error as Error)?.message ?? 'NSE MCP request failed'}</div>
                      <button onClick={() => pulseQ.refetch()} style={{
                        marginTop: 8, padding: '3px 10px', borderRadius: 4, fontSize: 10, cursor: 'pointer',
                        border: `1px solid ${RC.border}`, background: 'transparent', color: RC.sub,
                      }}>Retry</button>
                    </div>
                  )}
                  {pulse && (
                    <>
                      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8 }}>
                        {[
                          { label: 'Advancers', value: pulse.advancers, color: RC.green },
                          { label: 'Decliners', value: pulse.decliners, color: RC.red },
                          { label: 'Unchanged', value: pulse.unchanged, color: RC.muted },
                          { label: 'Cash cross-ups', value: pulse.cash_cross_up, color: RC.green },
                          { label: 'Cash cross-downs', value: pulse.cash_cross_dn, color: RC.red },
                          { label: 'Live symbols', value: pulse.live_symbols, color: RC.text },
                        ].map(item => (
                          <div key={item.label} style={{ background: RC.cell, border: `1px solid ${RC.border}`, borderRadius: 6, padding: '7px 9px' }}>
                            <div style={{ fontSize: 10, color: RC.muted }}>{item.label}</div>
                            <div style={{ fontSize: 18, fontWeight: 800, color: item.color, fontFamily: 'monospace' }}>{item.value}</div>
                          </div>
                        ))}
                      </div>
                      <div style={{ marginTop: 9, display: 'flex', flexDirection: 'column', gap: 3, fontSize: 10, color: RC.dim }}>
                        <div>
                          Quote <span style={{ color: RC.sub }}>{pulse.quote_time_display || '—'}</span>
                          {' · '}Fetched <span style={{ color: RC.sub }}>{pulse.fetched_time_ist}</span>
                          {' · '}History <span style={{ color: RC.sub }}>{pulse.history_symbols}</span>
                        </div>
                        {pulse.stale_quotes && <div style={{ color: RC.amber }}>Quotes are stale (cached fallback).</div>}
                        {pulse.warnings?.map((w, i) => <div key={i} style={{ color: RC.amber }}>{w}</div>)}
                        {!pulse.market_open && <div>Market closed — pulse refreshes automatically during equity hours (09:00–15:45 IST).</div>}
                      </div>
                    </>
                  )}
                </Card>

                <Card
                  title="Saved screens"
                  right={<Link to="/rsi-cross/screener" style={{ fontSize: 10, color: RC.green, textDecoration: 'none', fontWeight: 700 }}>Open screener →</Link>}
                >
                  {screensQ.isLoading && <LoadingBox label="Loading saved screens…" />}
                  {screensQ.isError && <div style={{ fontSize: 11, color: RC.amber }}>Saved screens unavailable.</div>}
                  {!screensQ.isLoading && !screensQ.isError && screens.length === 0 && (
                    <div style={{ fontSize: 11, color: RC.muted, lineHeight: 1.5 }}>
                      No saved screens yet. Set filters in the <Link to="/rsi-cross/screener" style={{ color: RC.green }}>Screener</Link> and click <b style={{ color: RC.sub }}>Save screen</b>.
                    </div>
                  )}
                  {screens.length > 0 && (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                      {screens.slice(0, 5).map(screen => (
                        <Link
                          key={screen.id}
                          to={`/rsi-cross/screener${screen.query_string ? `?${screen.query_string}` : ''}`}
                          style={{
                            display: 'block', textDecoration: 'none', padding: '7px 9px', borderRadius: 5,
                            border: `1px solid ${RC.border}`, background: RC.cell,
                          }}
                          onMouseEnter={e => (e.currentTarget.style.borderColor = RC.borderHi)}
                          onMouseLeave={e => (e.currentTarget.style.borderColor = RC.border)}
                        >
                          <div style={{ fontSize: 11, fontWeight: 700, color: RC.text }}>{screen.name}</div>
                          <div style={{ fontSize: 10, color: RC.muted, marginTop: 2 }}>{savedSummary(screen.query_string, screen.timeframe)}</div>
                        </Link>
                      ))}
                      {screens.length > 5 && <div style={{ fontSize: 10, color: RC.dim }}>+{screens.length - 5} more in Screener</div>}
                    </div>
                  )}
                </Card>
              </div>
            </>
          )}
        </>
      )}
    </div>
  )
}

export default RsiCrossDashboardPage
