import { useMemo, useRef, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api, getApiErrorDetail } from '../api/client'
import { brokerShort, formatInr, formatSignedInr } from '../format'
import { BrokerLogo } from '../components/BrokerLogo'

// ── Types ─────────────────────────────────────────────────────────────────────

type BrokerEntry = {
  provider:           string
  display_name?:      string
  connected:          boolean
  requires_reauth?:   boolean
  active?:            boolean
  holdings_count:     number
  positions_count?:   number
  last_synced?:       string | null
  last_error?:        string | null
}

type BrokerStatus = {
  connected:          boolean
  broker:             string | null
  client_id:          string | null
  holdings_count:     number
  positions_count?:   number
  last_synced:        string | null
  connection_mode?:   string | null
  brokers?:           BrokerEntry[]
}

type HoldingRow = {
  symbol:            string
  exchange:          string
  isin:              string | null
  qty:               number
  avg_cost:          number
  ltp:               number
  current_value:     number
  pnl:               number
  pnl_pct:           number
  last_synced:       string | null
  label:             string | null
  bull_run_score:    number | null
  sector:            string | null
  ml_bull_run_score: number | null
  rotation_signal:   string | null
  key_signal:        string | null
  broker?:           string
}

type HoldingsResponse = {
  holdings:    HoldingRow[]
  total:       number
  last_synced: string | null
  message?:    string
  broker?:     string
}

type PositionRow = {
  broker?:      string
  symbol:       string
  exchange:     string
  product:      string
  segment?:     string
  qty:          number
  avg_cost:     number
  ltp:          number
  pnl:          number
  last_synced?: string | null
}

type PositionsResponse = {
  positions: PositionRow[]
  total:     number
  broker?:   string
  message?:  string
}

type ProviderSyncResult = {
  provider:         string
  display_name?:    string
  status:           string
  holdings_count:   number
  positions_count?: number
  positions_error?: string
  trades_imported:  number
  error?:           string
  last_synced?:     string | null
}

type SyncResponse = {
  status?:           string
  broker?:           string
  brokers?:          string[]
  connection_mode?:  string
  holdings_count?:   number
  positions_count?:  number
  trades_imported?:  number
  error?:            string
  providers?:        ProviderSyncResult[]
}

// ── API ───────────────────────────────────────────────────────────────────────

const fetchStatus = (): Promise<BrokerStatus> =>
  api.get<BrokerStatus>('/broker/status').then(r => r.data)

const fetchHoldings = (broker?: string): Promise<HoldingsResponse> =>
  api.get<HoldingsResponse>('/broker/holdings', { params: broker ? { broker } : undefined }).then(r => r.data)

const fetchPositions = (broker?: string): Promise<PositionsResponse> =>
  api.get<PositionsResponse>('/broker/positions', { params: broker ? { broker } : undefined }).then(r => r.data)

async function triggerSync(): Promise<SyncResponse> {
  try {
    return (await api.post<SyncResponse>('/broker/sync', undefined, { timeout: 0 })).data
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Sync failed'))
  }
}

async function triggerSyncTrades(from_date: string, to_date: string): Promise<SyncResponse> {
  try {
    return (await api.post<SyncResponse>(
      '/broker/sync-trades',
      { from_date: from_date || null, to_date: to_date || null },
      { timeout: 0 },
    )).data
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Trade sync failed'))
  }
}

async function importCsv(holdingsFile?: File, tradesFile?: File) {
  const form = new FormData()
  if (holdingsFile) form.append('holdings_file', holdingsFile)
  if (tradesFile)   form.append('trades_file',   tradesFile)
  try {
    return (await api.post('/broker/import-csv', form, { timeout: 0 })).data
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Import failed'))
  }
}

// ── Badges ────────────────────────────────────────────────────────────────────

const LABEL_COLORS: Record<string, string> = {
  BULL_RUN: '#22C55E', EMERGING: '#10B981',
  WATCHLIST: '#F59E0B', NEUTRAL: '#64748B',
  ACCUMULATION: '#9575CD', MARKDOWN: '#EF4444',
}
const SIGNAL_COLORS: Record<string, string> = {
  'STRONG BUY':         '#22C55E',
  'MOMENTUM BUILDING':  '#10B981',
  'ACCUMULATION':       '#3B82F6',
  'SECTOR ROTATING IN': '#8B5CF6',
  'WATCHLIST':          '#F59E0B',
  'HOLD':               '#64748B',
  'REVIEW POSITION':    '#EF4444',
  'CONSIDER STOP LOSS': '#DC2626',
}

function LabelBadge({ label }: { label: string | null }) {
  if (!label) return <span style={{ color: '#334155' }}>--</span>
  const c = LABEL_COLORS[label] ?? '#64748B'
  return (
    <span style={{
      background: `${c}22`, color: c, border: `1px solid ${c}44`,
      borderRadius: 3, padding: '1px 5px', fontSize: 8.5, fontWeight: 700, whiteSpace: 'nowrap',
    }}>{label.replace('_', ' ')}</span>
  )
}

function SignalBadge({ signal }: { signal: string | null }) {
  if (!signal) return <span style={{ color: '#334155' }}>--</span>
  const c = SIGNAL_COLORS[signal] ?? '#64748B'
  return (
    <span style={{ color: c, fontSize: 9, fontWeight: 700, whiteSpace: 'nowrap' }}>{signal}</span>
  )
}

function PnlCell({ pnl, pct }: { pnl: number; pct: number }) {
  const c = pnl >= 0 ? '#22C55E' : '#EF4444'
  return (
    <span className="cf-num" style={{ color: c, fontWeight: 700, whiteSpace: 'nowrap' }}>
      {formatSignedInr(pnl)}
      <span style={{ color: c + 'AA', fontWeight: 500, marginLeft: 5 }}>
        ({pct >= 0 ? '+' : ''}{pct.toFixed(1)}%)
      </span>
    </span>
  )
}

// ── Tables ────────────────────────────────────────────────────────────────────

function HoldingsTable({ rows }: { rows: HoldingRow[] }) {
  return (
    <div style={{ overflowX: 'auto', maxHeight: '58vh', overflowY: 'auto' }}>
      <table className="cf-table" style={{ minWidth: 1040 }}>
        <thead>
          <tr>
            <th>Symbol</th>
            <th style={{ textAlign: 'right' }}>Qty</th>
            <th style={{ textAlign: 'right' }}>Avg Cost</th>
            <th style={{ textAlign: 'right' }}>LTP</th>
            <th style={{ textAlign: 'right' }}>Value</th>
            <th style={{ textAlign: 'right' }}>P&amp;L</th>
            <th>Label</th>
            <th style={{ textAlign: 'right' }}>Score</th>
            <th style={{ textAlign: 'right' }}>ML</th>
            <th>Sector</th>
            <th>Signal</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((h, i) => (
            <tr key={`${h.symbol}-${i}`}>
              <td>
                <a className="cf-symbol" href={`/stocks/${h.symbol}`}>{h.symbol}</a>
                {h.exchange && h.exchange !== 'NSE' && (
                  <span style={{ color: '#475569', fontSize: 9, marginLeft: 5 }}>{h.exchange}</span>
                )}
              </td>
              <td className="cf-num" style={{ textAlign: 'right', color: '#CBD5E1' }}>{h.qty}</td>
              <td className="cf-num" style={{ textAlign: 'right', color: '#94A3B8' }}>{h.avg_cost?.toFixed(2) ?? '--'}</td>
              <td className="cf-num" style={{ textAlign: 'right', color: '#E2E8F0' }}>{h.ltp ? h.ltp.toFixed(2) : '--'}</td>
              <td className="cf-num" style={{ textAlign: 'right', color: '#94A3B8' }}>{h.current_value != null ? formatInr(h.current_value) : '--'}</td>
              <td style={{ textAlign: 'right' }}><PnlCell pnl={h.pnl ?? 0} pct={h.pnl_pct ?? 0} /></td>
              <td><LabelBadge label={h.label} /></td>
              <td className="cf-num" style={{ textAlign: 'right' }}>
                {h.bull_run_score != null
                  ? <span style={{ color: h.bull_run_score >= 60 ? '#22C55E' : h.bull_run_score >= 35 ? '#F59E0B' : '#EF4444' }}>{h.bull_run_score.toFixed(0)}</span>
                  : <span style={{ color: '#334155' }}>--</span>}
              </td>
              <td className="cf-num" style={{ textAlign: 'right', color: '#64748B' }}>{h.ml_bull_run_score?.toFixed(0) ?? '--'}</td>
              <td style={{ color: '#64748B', fontSize: 9.5 }}>{h.sector ?? '--'}</td>
              <td><SignalBadge signal={h.key_signal} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function PositionsTable({ rows }: { rows: PositionRow[] }) {
  return (
    <div style={{ borderTop: '1px solid #1E2332' }}>
      <div style={{ padding: '7px 12px 2px', color: '#93C5FD', fontSize: 9.5, fontWeight: 700, letterSpacing: 1.4 }}>
        OPEN POSITIONS (F&amp;O / MTF) — {rows.length}
      </div>
      <div style={{ overflowX: 'auto' }}>
        <table className="cf-table" style={{ minWidth: 760 }}>
          <thead>
            <tr>
              <th>Symbol</th>
              <th>Product</th>
              <th>Segment</th>
              <th style={{ textAlign: 'right' }}>Net Qty</th>
              <th style={{ textAlign: 'right' }}>Avg</th>
              <th style={{ textAlign: 'right' }}>LTP</th>
              <th style={{ textAlign: 'right' }}>P&amp;L</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((p, i) => (
              <tr key={`${p.symbol}-${p.product}-${i}`}>
                <td style={{ color: '#E2E8F0', fontWeight: 700 }}>
                  {p.symbol}
                  <span style={{ color: '#475569', fontSize: 9, marginLeft: 5 }}>{p.exchange}</span>
                </td>
                <td style={{ color: '#CBD5E1' }}>{p.product || '--'}</td>
                <td style={{ color: '#64748B', fontSize: 9.5 }}>{p.segment || '--'}</td>
                <td className="cf-num" style={{ textAlign: 'right', color: p.qty < 0 ? '#F87171' : '#CBD5E1' }}>{p.qty}</td>
                <td className="cf-num" style={{ textAlign: 'right', color: '#94A3B8' }}>{p.avg_cost?.toFixed(2) ?? '--'}</td>
                <td className="cf-num" style={{ textAlign: 'right', color: '#E2E8F0' }}>{p.ltp ? p.ltp.toFixed(2) : '--'}</td>
                <td className="cf-num" style={{ textAlign: 'right', fontWeight: 700, color: (p.pnl ?? 0) >= 0 ? '#22C55E' : '#EF4444' }}>
                  {formatSignedInr(p.pnl)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ── Page ──────────────────────────────────────────────────────────────────────

export function BrokerPage() {
  const qc = useQueryClient()
  const { data: status } = useQuery<BrokerStatus>({
    queryKey: ['broker-status'],
    queryFn: fetchStatus,
    refetchInterval: 30_000,
  })

  const [active, setActive] = useState<string | null>(null)
  const [fromDate, setFromDate] = useState('')
  const [toDate, setToDate] = useState('')
  const [showCsv, setShowCsv] = useState(false)
  const [syncMsg, setSyncMsg] = useState<{ text: string; ok: boolean } | null>(null)
  const holdingsRef = useRef<HTMLInputElement>(null)
  const tradesRef = useRef<HTMLInputElement>(null)

  const brokerTabs = useMemo<BrokerEntry[]>(() => {
    const connected = (status?.brokers ?? []).filter(b => b.connected)
    if (connected.length) return connected
    // Legacy encrypted REST connection (no MCP brokers) keeps a single tab.
    if (status?.connected && status.broker) {
      return [{
        provider: status.broker,
        display_name: brokerShort(status.broker),
        connected: true,
        holdings_count: status.holdings_count,
        positions_count: status.positions_count ?? 0,
        last_synced: status.last_synced,
      }]
    }
    return []
  }, [status])

  const resolved = active && brokerTabs.some(b => b.provider === active) ? active : (brokerTabs[0]?.provider ?? '')
  const activeBroker = brokerTabs.find(b => b.provider === resolved)

  const holdingsQuery = useQuery<HoldingsResponse>({
    queryKey: ['broker-holdings', resolved],
    queryFn: () => fetchHoldings(resolved || undefined),
    enabled: !!resolved,
  })
  const positionsQuery = useQuery<PositionsResponse>({
    queryKey: ['broker-positions', resolved],
    queryFn: () => fetchPositions(resolved || undefined),
    enabled: !!resolved,
  })

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['broker-status'] })
    qc.invalidateQueries({ queryKey: ['broker-holdings'] })
    qc.invalidateQueries({ queryKey: ['broker-positions'] })
    qc.invalidateQueries({ queryKey: ['portfolio'] })
  }

  const summarizeSync = (d: SyncResponse, tradeMode: boolean): { text: string; ok: boolean } => {
    const rows = d.providers ?? []
    const failed = rows.filter(r => r.status !== 'DONE')
    const parts = rows.map(r => `${brokerShort(r.provider)} ${r.holdings_count}`)
    const holdings = d.holdings_count ?? 0
    const trades = d.trades_imported ?? 0
    const posCount = d.positions_count ?? rows.reduce((s, r) => s + (r.positions_count ?? 0), 0)
    let text = rows.length > 1
      ? `Synced ${holdings} holdings across ${rows.length} brokers (${parts.join(' · ')})`
      : `Synced ${holdings} holdings`
    if (posCount > 0) text += ` · ${posCount} open position${posCount === 1 ? '' : 's'}`
    if (tradeMode || trades > 0) text += ` · ${trades} trades imported`
    if (failed.length) {
      text += ` — failed: ${failed.map(f => `${brokerShort(f.provider)}: ${f.error ?? 'error'}`).join('; ')}`
    }
    const posWarn = rows.filter(r => r.positions_error).map(r => `${brokerShort(r.provider)} positions: ${r.positions_error}`)
    if (posWarn.length) text += ` (${posWarn.join('; ')})`
    return { text, ok: failed.length === 0 }
  }

  const syncMut = useMutation({
    mutationFn: triggerSync,
    onSuccess: d => { setSyncMsg(summarizeSync(d, false)); invalidate() },
    onError: e => setSyncMsg({ text: (e as Error).message, ok: false }),
  })
  const tradesMut = useMutation({
    mutationFn: () => triggerSyncTrades(fromDate, toDate),
    onSuccess: d => { setSyncMsg(summarizeSync(d, true)); invalidate() },
    onError: e => setSyncMsg({ text: (e as Error).message, ok: false }),
  })
  const csvMut = useMutation({
    mutationFn: () => importCsv(holdingsRef.current?.files?.[0], tradesRef.current?.files?.[0]),
    onSuccess: d => {
      setSyncMsg({ text: `Imported ${d.holdings_count} holdings, ${d.trades_imported} trades.`, ok: true })
      invalidate()
    },
    onError: e => setSyncMsg({ text: (e as Error).message, ok: false }),
  })

  const busy = syncMut.isPending || tradesMut.isPending || csvMut.isPending

  if (!status) return (
    <div style={{ color: '#64748B', padding: 40, textAlign: 'center', fontSize: 11 }}>Loading broker...</div>
  )

  const rows = holdingsQuery.data?.holdings ?? []
  const openPositions = positionsQuery.data?.positions ?? []
  const totalValue = rows.reduce((s, h) => s + (h.current_value ?? 0), 0)
  const totalPnl = rows.reduce((s, h) => s + (h.pnl ?? 0), 0)
  const totalInvested = totalValue - totalPnl
  const totalPct = totalInvested > 0 ? (totalPnl / totalInvested) * 100 : 0
  const pnlColor = totalPnl >= 0 ? '#22C55E' : '#EF4444'
  const activeName = activeBroker ? brokerShort(activeBroker.provider) : ''

  return (
    <div style={{ maxWidth: 1360, display: 'flex', flexDirection: 'column' }}>
      {/* Header + broker status in one compact strip */}
      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 12, marginBottom: 8 }}>
        <h1 style={{ color: '#E2E8F0', fontSize: 16, fontWeight: 700, letterSpacing: 3, margin: 0 }}>BROKER</h1>
        <span style={{ color: '#475569', fontSize: 10 }}>
          Read-only broker MCP · no orders · separate book per broker
        </span>
      </div>

      <div className="cf-panel-box" style={{
        display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap',
        padding: '6px 10px', marginBottom: 10, fontSize: 10.5,
      }}>
        <span className={`cf-dot ${brokerTabs.length ? 'on' : ''}`} />
        {brokerTabs.length === 0 ? (
          <span style={{ color: '#94A3B8' }}>No broker connected</span>
        ) : (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            {brokerTabs.map((b, idx) => (
              <span key={b.provider} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                {idx > 0 && <span style={{ color: '#334155' }}>·</span>}
                <span style={{ color: '#22C55E', fontWeight: 700 }}>{brokerShort(b.provider)}</span>
                <span className="cf-num" style={{ color: '#94A3B8' }}>{b.holdings_count} holdings</span>
                {(b.positions_count ?? 0) > 0 && (
                  <span className="cf-num" style={{ color: '#93C5FD' }}>+{b.positions_count} open pos</span>
                )}
                {b.requires_reauth && <span style={{ color: '#F59E0B', fontWeight: 700 }}>REAUTH</span>}
              </span>
            ))}
            <span style={{ color: '#64748B' }}>
              · {status.holdings_count} total{status.last_synced ? ` · last sync ${status.last_synced}` : ''}
            </span>
          </div>
        )}
        <Link to="/settings" style={{ marginLeft: 'auto', color: '#60A5FA', fontSize: 10, textDecoration: 'none' }}>
          Manage in Settings → Broker Integration
        </Link>
      </div>

      {brokerTabs.length === 0 ? (
        <div className="cf-panel-box" style={{ padding: '22px 16px', textAlign: 'center' }}>
          <span style={{ color: '#64748B', fontSize: 11 }}>
            Connect a broker MCP to sync holdings, MTF/F&amp;O positions and trades.
          </span>
          <Link to="/settings" style={{
            marginLeft: 10, color: '#22C55E', fontSize: 11, fontWeight: 700, textDecoration: 'none',
          }}>
            Open Settings → Broker Integration
          </Link>
        </div>
      ) : (
        <>
          {/* Broker tabs + compact action toolbar */}
          <div style={{
            display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between',
            gap: 10, flexWrap: 'wrap',
          }}>
            <div role="tablist" aria-label="Connected brokers" style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
              {brokerTabs.map(b => (
                <button
                  key={b.provider}
                  role="tab"
                  aria-selected={resolved === b.provider}
                  className="cf-tab"
                  onClick={() => setActive(b.provider)}
                  title={b.last_synced ? `Last synced ${b.last_synced}` : 'Not synced yet'}
                >
                  <BrokerLogo provider={b.provider} size={16} />
                  <span>{brokerShort(b.provider)}</span>
                  <span className="cf-count">{b.holdings_count}</span>
                  {(b.positions_count ?? 0) > 0 && (
                    <span className="cf-count" style={{ color: '#93C5FD' }}>+{b.positions_count} pos</span>
                  )}
                </button>
              ))}
            </div>

            <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap', paddingBottom: 2 }}>
              <input
                className="cf-input" type="date" aria-label="Trade history from date"
                value={fromDate} onChange={e => setFromDate(e.target.value)}
                style={{ width: 112, colorScheme: 'dark' }} title="Trade history from (optional)"
              />
              <input
                className="cf-input" type="date" aria-label="Trade history to date"
                value={toDate} onChange={e => setToDate(e.target.value)}
                style={{ width: 112, colorScheme: 'dark' }} title="Trade history to (optional)"
              />
              <button
                className="cf-btn" style={{ border: '1px solid #22C55E', color: '#22C55E' }}
                onClick={() => syncMut.mutate()} disabled={!brokerTabs.length || busy}
              >
                {syncMut.isPending ? 'Syncing...' : brokerTabs.length > 1 ? 'Sync All Brokers' : 'Sync Holdings'}
              </button>
              <button
                className="cf-btn" style={{ border: '1px solid #8B5CF6', color: '#A78BFA' }}
                onClick={() => tradesMut.mutate()} disabled={!brokerTabs.length || busy}
              >
                {tradesMut.isPending ? 'Importing...' : 'Sync + Import Trades'}
              </button>
              <button
                className="cf-btn" style={{ border: '1px solid #334155', color: '#94A3B8' }}
                onClick={() => setShowCsv(v => !v)} aria-expanded={showCsv}
              >
                CSV {showCsv ? '▴' : '▾'}
              </button>
            </div>
          </div>

          {/* Collapsible CSV import — one compact line */}
          {showCsv && (
            <div className="cf-panel-box" style={{
              display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap',
              padding: '7px 10px', marginTop: 6, borderRadius: 6, fontSize: 10,
            }}>
              <span style={{ color: '#64748B' }}>CSV import</span>
              <input ref={holdingsRef} type="file" accept=".csv" aria-label="Holdings CSV"
                className="cf-input" style={{ padding: '3px 6px', width: 190, color: '#94A3B8' }} />
              <input ref={tradesRef} type="file" accept=".csv" aria-label="Trades CSV"
                className="cf-input" style={{ padding: '3px 6px', width: 190, color: '#94A3B8' }} />
              <button
                className="cf-btn" style={{ border: '1px solid #F59E0B', color: '#F59E0B' }}
                onClick={() => csvMut.mutate()} disabled={busy}
              >
                {csvMut.isPending ? 'Importing...' : 'Import CSV'}
              </button>
              <span style={{ color: '#475569' }}>Holdings CSV + optional trades CSV (date, symbol, action, qty, price)</span>
            </div>
          )}

          {syncMsg && (
            <div role="status" style={{
              color: syncMsg.ok ? '#22C55E' : '#F59E0B', fontSize: 10.5, marginTop: 6, lineHeight: 1.45,
            }}>
              {syncMsg.text}
            </div>
          )}

          {/* Selected broker book */}
          <div className="cf-panel" style={{ marginTop: 8 }}>
            <div style={{
              display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap',
              padding: '7px 12px', borderBottom: '1px solid #1E2332', fontSize: 10,
            }}>
              <span style={{ color: '#E2E8F0', fontWeight: 700, letterSpacing: 0.4 }}>
                {activeName} BOOK
              </span>
              {holdingsQuery.data ? (
                <>
                  <span style={{ color: '#64748B' }}>
                    Holdings <b className="cf-num" style={{ color: '#E2E8F0' }}>{rows.length}</b>
                  </span>
                  <span style={{ color: '#64748B' }}>
                    Value <b className="cf-num" style={{ color: '#E2E8F0' }}>{formatInr(totalValue)}</b>
                  </span>
                  <span style={{ color: '#64748B' }}>
                    P&amp;L{' '}
                    <b className="cf-num" style={{ color: pnlColor }}>
                      {formatSignedInr(totalPnl)} ({totalPct >= 0 ? '+' : ''}{totalPct.toFixed(2)}%)
                    </b>
                  </span>
                </>
              ) : (
                <span style={{ color: '#64748B' }}>Loading book…</span>
              )}
              <span style={{ color: '#64748B' }}>
                Open F&amp;O/MTF positions{' '}
                <b className="cf-num" style={{ color: openPositions.length ? '#93C5FD' : '#64748B' }}>
                  {openPositions.length}
                </b>
              </span>
              {activeBroker?.provider === 'hdfc-sky' && (
                <span style={{ color: '#475569' }} title="HDFC quantity uses net_holding_quantity (free + pledged/MTF shares)">
                  includes pledged / MTF shares
                </span>
              )}
              <span style={{ marginLeft: 'auto', color: '#64748B', display: 'inline-flex', gap: 10, alignItems: 'center' }}>
                {holdingsQuery.data?.last_synced && (
                  <span className="cf-num">synced {holdingsQuery.data.last_synced}</span>
                )}
                <Link to="/portfolio" style={{ color: '#60A5FA', textDecoration: 'none' }}>
                  Open in Portfolio →
                </Link>
              </span>
            </div>

            {holdingsQuery.isLoading && (
              <div style={{ padding: '20px 12px', color: '#64748B', fontSize: 10.5 }}>Loading holdings…</div>
            )}
            {holdingsQuery.isError && (
              <div style={{ padding: '12px', color: '#F59E0B', fontSize: 10.5 }}>
                Could not load holdings for {activeName}: {(holdingsQuery.error as Error).message}
                <button
                  className="cf-btn" style={{ marginLeft: 8, border: '1px solid #334155', color: '#94A3B8' }}
                  onClick={() => holdingsQuery.refetch()}
                >Retry</button>
              </div>
            )}
            {!holdingsQuery.isLoading && !holdingsQuery.isError && rows.length === 0 && (
              <div style={{ padding: '18px 12px', color: '#64748B', fontSize: 10.5 }}>
                {holdingsQuery.data?.message ?? `No holdings synced for ${activeName}. Click Sync to pull from this broker.`}
              </div>
            )}
            {rows.length > 0 && <HoldingsTable rows={rows} />}

            {positionsQuery.isError && (
              <div style={{ borderTop: '1px solid #1E2332', padding: '7px 12px', color: '#F59E0B', fontSize: 10 }}>
                Could not load open positions: {(positionsQuery.error as Error).message}
              </div>
            )}
            {openPositions.length > 0 && <PositionsTable rows={openPositions} />}
          </div>
        </>
      )}
    </div>
  )
}
