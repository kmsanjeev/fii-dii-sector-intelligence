import { useRef, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, getApiErrorDetail } from '../api/client'
import { brokerShort, formatInr, formatSignedInr } from '../format'
import { BrokerLogo } from '../components/BrokerLogo'

// ── Types ─────────────────────────────────────────────────────────────────────

type Position = {
  symbol:              string
  qty:                 number
  avg_cost:            number | null
  invested:            number | null
  ltp:                 number | null
  current_value:       number | null
  unrealized_pnl:      number | null
  unrealized_pnl_pct:  number | null
  sector:              string | null
  bull_run_label:      string | null
  bull_run_score:      number | null
  ml_bull_run_score:   number | null
  ml_label:            string | null
  ann_score_30d:       number | null
  corp_confidence:     number | null
  rotation_signal:     string | null
  key_signal:          string | null
  stop_loss:           number | null
  target_1atr:         number | null
  target_2atr:         number | null
  first_bought:        string | null
  product?:            string | null
}

type SectorConc = { sector: string; value: number; pct: number }

type Analytics = {
  total_invested:       number
  current_value:        number
  unrealized_pnl:       number
  unrealized_pnl_pct:   number
  num_positions:        number
  avg_bull_run_score:   number
  sector_concentration: SectorConc[]
  label_distribution:   Record<string, number>
}

type BrokerPositionRow = {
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

type BrokerPortfolio = {
  provider:        string
  account_key?:    string | null
  short_code?:     string | null
  label?:          string | null
  display_name?:   string
  active?:         boolean
  holdings_count:  number
  positions_count: number
  analytics:       Analytics
  positions:       Position[]
  open_positions:  BrokerPositionRow[]
}

type Portfolio = {
  analytics: Analytics
  positions: Position[]
  brokers?:  BrokerPortfolio[]
  ledger?:   BrokerPortfolio
}

type RiskSnapshot = {
  run_date:            string
  portfolio_value:     number
  n_positions:         number
  n_excluded:          number
  common_days:         number
  var_hist_95_1d:      number
  var_hist_99_1d:      number
  var_hist_95_10d:     number
  var_hist_99_10d:     number
  var_param_95_1d:     number
  var_param_99_1d:     number
  es_hist_975_1d:      number
  es_hist_99_1d:       number
  vol_annualized_pct:  number
  beta_vs_nifty50_ew:  number | null
  max_drawdown_pct:    number
}

type RiskComponent = {
  symbol:                string
  sector:                string
  weight_pct:            number | null
  standalone_vol_pct:    number | null
  component_var_95_1d:   number | null
  risk_contribution_pct: number | null
  status:                string
}

type RiskData = {
  snapshot:   RiskSnapshot
  components: RiskComponent[]
  history:    { run_date: string; var_hist_95_1d: number; es_hist_975_1d: number }[]
}

type StressScenario = {
  scenario:           string
  scenario_type:      'HISTORICAL' | 'HYPOTHETICAL'
  label:              string
  window_start:       string
  window_end:         string
  portfolio_value:    number
  pnl:                number
  pnl_pct:            number
  n_symbol_basis:     number
  n_sector_basis:     number
  n_market_basis:     number
  worst_position:     string
  worst_position_pct: number
}

type FactorExposure = {
  factor:                    string
  factor_type:               'SECTOR' | 'STYLE'
  exposure:                  number
  factor_vol_annualized_pct: number
  var_contribution_pct:      number
}

type FactorData = {
  summary: {
    run_date:                 string
    universe_size:            number
    mean_daily_r2:            number
    n_positions_modeled:      number
    total_vol_annualized_pct: number | null
    systematic_vol_pct:       number | null
    idiosyncratic_vol_pct:    number | null
    systematic_share_pct:     number | null
  }
  exposures: FactorExposure[]
}

type McResult = {
  run_date:        string
  horizon_days:    number
  n_paths:         number
  portfolio_value: number
  mc_var_95:       number
  mc_var_99:       number
  mc_es_975:       number
  mc_es_99:        number
  pnl_std:         number
  pnl_p01:         number
  pnl_p99:         number
}

type McBin = { horizon_days: number; bin_left: number; bin_right: number; count: number }

type McData = { results: McResult[]; distribution: McBin[] }

// ── API helpers ───────────────────────────────────────────────────────────────

function failureStatus(err: unknown): number | undefined {
  return (err as { response?: { status?: number } } | null)?.response?.status
}

async function fetchPortfolio(): Promise<Portfolio> {
  try {
    // Portfolio overlays broker snapshots + announcement history; allow more
    // than the default 15s timeout on the first cold request.
    return (await api.get<Portfolio>('/portfolio', { timeout: 60_000 })).data
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Failed to load portfolio'))
  }
}

async function postTransaction(action: 'buy' | 'sell', body: object): Promise<void> {
  try {
    await api.post(`/portfolio/${action}`, body)
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Transaction failed'))
  }
}

async function deletePosition(symbol: string): Promise<void> {
  try {
    await api.delete(`/portfolio/positions/${symbol}`)
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Delete failed'))
  }
}

type ImportResult = { imported: number; skipped: number; errors: { row: number; reason: string }[] }

async function postImportCsv(file: File): Promise<ImportResult> {
  const fd = new FormData()
  fd.append('file', file)
  try {
    return (await api.post<ImportResult>('/portfolio/import', fd, { timeout: 0 })).data
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Import failed'))
  }
}

type BrokerStatusEntry = {
  provider:         string
  display_name?:    string
  connected:        boolean
  requires_reauth?: boolean
  active?:          boolean
  holdings_count:   number
  positions_count?: number
  last_synced?:     string | null
}

type BrokerConnectionStatus = {
  connected:      boolean
  broker:         string | null
  client_id:      string | null
  holdings_count: number
  last_synced:    string | null
  brokers?:       BrokerStatusEntry[]
}

type SyncProviderResult = {
  provider:        string
  account_key?:    string | null
  short_code?:     string | null
  display_name?:   string
  status:          string
  holdings_count:  number
  trades_imported: number
  positions_count?: number
  error?:          string
}

type SyncTradesResult = {
  status?:          string
  broker?:          string
  brokers?:         string[]
  holdings_count?:  number
  trades_imported?: number
  providers?:       SyncProviderResult[]
  error?:           string
}

async function syncBrokerTrades(): Promise<SyncTradesResult> {
  try {
    return (await api.post<SyncTradesResult>(
      '/broker/sync-trades',
      { from_date: '', to_date: '' },
      { timeout: 0 },
    )).data
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Broker sync failed'))
  }
}

// ── Broker sync strip (compact, syncs every connected broker) ─────────────────

function BrokerSyncBar() {
  const qc = useQueryClient()
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null)
  const { data: broker, isLoading, isError } = useQuery<BrokerConnectionStatus>({
    queryKey: ['broker-status'],
    queryFn: () => api.get<BrokerConnectionStatus>('/broker/status').then(r => r.data),
    refetchInterval: 30000,
    retry: false,
  })

  const syncMutation = useMutation({
    mutationFn: syncBrokerTrades,
    onSuccess: (result) => {
      const rows = result.providers ?? []
      const failed = rows.filter(r => r.status !== 'DONE')
      const rowLabel = (r: SyncProviderResult) =>
        `${brokerShort(r.provider)}${r.short_code ? ` · ${r.short_code}` : ''}`
      const hasAccountLabels = rows.some(r => !!r.short_code || !!(r.account_key && r.account_key !== r.provider))
      const scopeWord = hasAccountLabels ? 'accounts' : 'brokers'
      const base = rows.length > 1
        ? `Synced ${result.holdings_count ?? 0} holdings across ${rows.length} ${scopeWord} (${rows.map(r => `${rowLabel(r)} ${r.holdings_count}`).join(' · ')}) + ${result.trades_imported ?? 0} trades imported.`
        : `Synced ${result.holdings_count ?? 0} holdings + ${result.trades_imported ?? 0} trades imported.`
      const text = failed.length
        ? `${base} Warnings: ${failed.map(f => `${rowLabel(f)}: ${f.error ?? 'error'}`).join('; ')}`
        : base
      setMsg({ text, ok: failed.length === 0 })
      qc.invalidateQueries({ queryKey: ['portfolio'] })
      qc.invalidateQueries({ queryKey: ['portfolio_transactions'] })
      qc.invalidateQueries({ queryKey: ['broker-status'] })
      qc.invalidateQueries({ queryKey: ['portfolio_risk'] })
      qc.invalidateQueries({ queryKey: ['portfolio_stress'] })
      qc.invalidateQueries({ queryKey: ['portfolio_factors'] })
      qc.invalidateQueries({ queryKey: ['portfolio_mc'] })
    },
    onError: (err: Error) => setMsg({ text: err.message, ok: false }),
  })

  const connected = !!broker?.connected
  const entries = (broker?.brokers ?? []).filter(b => b.connected)

  return (
    <div className="cf-panel-box" style={{
      display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap',
      padding: '6px 10px', marginBottom: 10, fontSize: 10.5,
    }}>
      <span className={`cf-dot ${connected ? 'on' : ''}`} />
      <div style={{ color: '#94A3B8', display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
        {isLoading ? (
          'Checking broker connection...'
        ) : isError ? (
          'Broker connection status unavailable.'
        ) : connected ? (
          <>
            {entries.length > 1 ? (
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                {entries.map((b, idx) => (
                  <span key={b.provider} style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                    {idx > 0 && <span style={{ color: '#334155' }}>·</span>}
                    <span style={{ color: '#E2E8F0', fontWeight: 700 }}>{brokerShort(b.provider).toUpperCase()}</span>
                    <span className="cf-num" style={{ color: '#94A3B8' }}>{b.holdings_count}</span>
                  </span>
                ))}
              </span>
            ) : (
              <>
                Broker:{' '}
                <span style={{ color: '#E2E8F0', fontWeight: 700 }}>
                  {(entries[0]?.provider ?? broker?.broker ?? '').toUpperCase()}
                </span>
              </>
            )}
            <span style={{ color: '#64748B' }}>· {broker?.holdings_count ?? 0} synced holdings</span>
            {entries.length > 1 && <span style={{ color: '#64748B' }}>across {entries.length} brokers</span>}
            {broker?.last_synced && <span style={{ color: '#64748B' }}>· last synced {broker.last_synced}</span>}
          </>
        ) : (
          'No broker connected'
        )}
      </div>

      {msg && (
        <span style={{ color: msg.ok ? '#22C55E' : '#EF4444', fontSize: 10 }}>{msg.text}</span>
      )}

      <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 10 }}>
        {connected ? (
          <>
            <button
              className="cf-btn" onClick={() => syncMutation.mutate()} disabled={syncMutation.isPending}
              style={{ border: '1px solid #22C55E', color: '#22C55E' }}
            >
              {syncMutation.isPending ? 'Syncing...' : 'Sync Holdings + Trades'}
            </button>
            <a href="/settings" style={{ color: '#60A5FA', fontSize: 10, textDecoration: 'none' }}>Broker settings</a>
          </>
        ) : (
          <>
            <a href="/settings" style={{ color: '#60A5FA', fontSize: 10, textDecoration: 'none' }}>Connect broker</a>
          </>
        )}
      </div>
    </div>
  )
}

// ── Small reusable UI pieces ──────────────────────────────────────────────────

const LABEL_COLORS: Record<string, string> = {
  BULL_RUN:     '#22C55E',
  EMERGING:     '#10B981',
  WATCHLIST:    '#F59E0B',
  NEUTRAL:      '#64748B',
  ACCUMULATION: '#9575CD',
  MARKDOWN:     '#EF4444',
}

function LabelBadge({ label }: { label: string | null }) {
  if (!label) return <span style={{ color: '#334155' }}>--</span>
  const c = LABEL_COLORS[label] ?? '#64748B'
  return (
    <span style={{
      background: c + '22', color: c,
      border: `1px solid ${c}`, borderRadius: 3,
      padding: '1px 7px', fontSize: 9, fontWeight: 700, whiteSpace: 'nowrap',
    }}>
      {label.replace('_', ' ')}
    </span>
  )
}

function PnlCell({ val, pct }: { val: number | null; pct: number | null }) {
  if (val == null) return <span style={{ color: '#334155' }}>--</span>
  const c = val >= 0 ? '#22C55E' : '#EF4444'
  return (
    <span className="cf-num" style={{ color: c, fontWeight: 700, whiteSpace: 'nowrap' }}>
      {formatSignedInr(val)}
      <span style={{ fontSize: 9, marginLeft: 5, color: c + 'BB' }}>
        ({(pct ?? 0) >= 0 ? '+' : ''}{(pct ?? 0).toFixed(1)}%)
      </span>
    </span>
  )
}

function SummaryCard({ label, value, color = '#E2E8F0', sub }: {
  label: string; value: string; color?: string; sub?: string
}) {
  return (
    <div style={{
      background: '#141720', border: '1px solid #1E2332',
      borderRadius: 6, padding: '14px 18px', flex: 1, minWidth: 140,
    }}>
      <div style={{ color: '#64748B', fontSize: 9, letterSpacing: 2, marginBottom: 6 }}>{label}</div>
      <div style={{ color, fontSize: 20, fontWeight: 700 }}>{value}</div>
      {sub && <div style={{ color: '#64748B', fontSize: 10, marginTop: 4 }}>{sub}</div>}
    </div>
  )
}

function Kpi({ label, value, sub, color }: { label: string; value: string; sub?: string; color?: string }) {
  return (
    <div className="cf-kpi">
      <div className="cf-kpi-label">{label}</div>
      <div className="cf-kpi-value cf-num" style={{ color: color ?? '#E2E8F0' }}>{value}</div>
      {sub && <div className="cf-kpi-sub">{sub}</div>}
    </div>
  )
}

function signalColor(signal: string | null): string {
  if (!signal) return '#64748B'
  if (signal === 'STRONG BUY SIGNAL' || signal === 'MOMENTUM BUILDING') return '#22C55E'
  if (signal === 'ACCUMULATION')       return '#10B981'
  if (signal === 'SECTOR ROTATING IN') return '#3B82F6'
  if (signal === 'REVIEW POSITION' || signal === 'CONSIDER STOP LOSS')  return '#EF4444'
  if (signal === 'WATCHLIST')          return '#F59E0B'
  return '#94A3B8'
}

// ── Input / table style constants (shared with lower risk panels) ────────────

const inp: React.CSSProperties = {
  background: '#0A0D14', border: '1px solid #1E2332', borderRadius: 4,
  color: '#E2E8F0', padding: '5px 10px', fontSize: 11, outline: 'none',
}
const th: React.CSSProperties = { padding: '6px 8px', textAlign: 'left', fontWeight: 600, whiteSpace: 'nowrap' }
const td: React.CSSProperties = { padding: '6px 8px' }
const ghostBtn: React.CSSProperties = {
  padding: '2px 8px', borderRadius: 3, border: '1px solid #334155',
  background: 'transparent', color: '#64748B', cursor: 'pointer', fontSize: 10,
}
const dangerBtn: React.CSSProperties = {
  padding: '2px 8px', borderRadius: 3, border: '1px solid #EF4444',
  background: '#EF444422', color: '#EF4444', cursor: 'pointer', fontSize: 10, marginRight: 4,
}

// ── Book tables ───────────────────────────────────────────────────────────────

function ProductBadge({ product }: { product?: string | null }) {
  const raw = (product || 'Cash').trim()
  const isMtf = /MTF/i.test(raw)
  const tone = isMtf
    ? { border: '#F59E0B55', background: '#F59E0B18', color: '#F59E0B' }
    : { border: '#33415588', background: '#1E293B66', color: '#94A3B8' }
  return (
    <span style={{
      display: 'inline-block', padding: '1px 6px', borderRadius: 3,
      border: `1px solid ${tone.border}`, background: tone.background,
      color: tone.color, fontSize: 9, fontWeight: 700, lineHeight: 1.5,
    }}>
      {isMtf ? 'MTF' : raw}
    </span>
  )
}

type PositionSortKey =
  | 'symbol' | 'product' | 'qty' | 'avg_cost' | 'ltp' | 'invested' | 'current_value'
  | 'unrealized_pnl' | 'bull_run_label' | 'bull_run_score' | 'ml_bull_run_score'
  | 'sector' | 'key_signal' | 'stop_loss' | 'target_1atr' | 'target_2atr'

type SortState = { key: PositionSortKey; dir: 'asc' | 'desc' }

function positionSortValue(p: Position, key: PositionSortKey): string | number | null {
  switch (key) {
    case 'symbol':             return p.symbol
    case 'product':            return p.product ?? 'Cash'
    case 'qty':                return p.qty
    case 'avg_cost':           return p.avg_cost
    case 'ltp':                return p.ltp
    case 'invested':           return p.invested
    case 'current_value':      return p.current_value
    case 'unrealized_pnl':     return p.unrealized_pnl
    case 'bull_run_label':     return p.bull_run_label
    case 'bull_run_score':     return p.bull_run_score
    case 'ml_bull_run_score':  return p.ml_bull_run_score
    case 'sector':             return p.sector
    case 'key_signal':         return p.key_signal
    case 'stop_loss':          return p.stop_loss
    case 'target_1atr':        return p.target_1atr
    case 'target_2atr':        return p.target_2atr
  }
}

function makePositionComparator(sort: SortState) {
  const dir = sort.dir === 'asc' ? 1 : -1
  return (a: Position, b: Position) => {
    const av = positionSortValue(a, sort.key)
    const bv = positionSortValue(b, sort.key)
    if (av == null && bv == null) return a.symbol.localeCompare(b.symbol)
    if (av == null) return 1
    if (bv == null) return -1
    let cmp: number
    if (typeof av === 'number' && typeof bv === 'number') {
      cmp = av - bv
    } else {
      cmp = String(av).localeCompare(String(bv), undefined, { sensitivity: 'base' })
    }
    if (cmp === 0) return a.symbol.localeCompare(b.symbol)
    return cmp * dir
  }
}

function SortableTh({
  label, sortKey, sort, onSort, align, style,
}: {
  label: string
  sortKey: PositionSortKey
  sort: SortState
  onSort: (key: PositionSortKey) => void
  align?: 'left' | 'right' | 'center'
  style?: React.CSSProperties
}) {
  const active = sort.key === sortKey
  const arrow = active ? (sort.dir === 'asc' ? ' ▲' : ' ▼') : ''
  return (
    <th
      onClick={() => onSort(sortKey)}
      aria-sort={active ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none'}
      title={`Sort by ${label}`}
      style={{
        ...style,
        textAlign: align ?? 'left',
        cursor: 'pointer',
        userSelect: 'none',
        color: active ? '#E2E8F0' : undefined,
      }}
    >
      {label}{arrow}
    </th>
  )
}

function PortfolioPositionsTable({
  rows, showInvested = false, showRemove = false, delSym = null,
  onAskDelete, onConfirmDelete, onCancelDelete, deleting = false,
}: {
  rows: Position[]
  showInvested?: boolean
  showRemove?: boolean
  delSym?: string | null
  onAskDelete?: (symbol: string) => void
  onConfirmDelete?: (symbol: string) => void
  onCancelDelete?: () => void
  deleting?: boolean
}) {
  const [sort, setSort] = useState<SortState>({ key: 'current_value', dir: 'desc' })
  const toggleSort = (key: PositionSortKey) => {
    setSort(prev => {
      if (prev.key === key) return { key, dir: prev.dir === 'asc' ? 'desc' : 'asc' }
      const asc = key === 'symbol' || key === 'product' || key === 'sector' || key === 'bull_run_label' || key === 'key_signal'
      return { key, dir: asc ? 'asc' : 'desc' }
    })
  }
  const sorted = rows.slice().sort(makePositionComparator(sort))
  const sortProps = { sort, onSort: toggleSort }
  return (
    <div style={{ overflowX: 'auto', maxHeight: '56vh', overflowY: 'auto' }}>
      <table className="cf-table" style={{ minWidth: showInvested ? 1360 : 1260 }}>
        <thead>
          <tr>
            <SortableTh label="Symbol" sortKey="symbol" {...sortProps} />
            <SortableTh label="Product" sortKey="product" align="center" {...sortProps} />
            <SortableTh label="Qty" sortKey="qty" align="right" {...sortProps} />
            <SortableTh label="Avg Cost" sortKey="avg_cost" align="right" {...sortProps} />
            <SortableTh label="LTP" sortKey="ltp" align="right" {...sortProps} />
            {showInvested && <SortableTh label="Invested" sortKey="invested" align="right" {...sortProps} />}
            <SortableTh label="Value" sortKey="current_value" align="right" {...sortProps} />
            <SortableTh label="P&L" sortKey="unrealized_pnl" align="right" {...sortProps} />
            <SortableTh label="Long SL" sortKey="stop_loss" align="right" {...sortProps} />
            <SortableTh label="Target 1" sortKey="target_1atr" align="right" {...sortProps} />
            <SortableTh label="Target 2" sortKey="target_2atr" align="right" {...sortProps} />
            <SortableTh label="Label" sortKey="bull_run_label" align="center" {...sortProps} />
            <SortableTh label="Score" sortKey="bull_run_score" align="right" {...sortProps} />
            <SortableTh label="ML" sortKey="ml_bull_run_score" align="right" {...sortProps} />
            <SortableTh label="Sector" sortKey="sector" {...sortProps} />
            <SortableTh label="Signal" sortKey="key_signal" {...sortProps} />
            {showRemove && <th />}
          </tr>
        </thead>
        <tbody>
          {sorted.map((p, idx) => (
            <tr key={`${p.symbol}-${p.product ?? 'Cash'}-${idx}`}>
              <td>
                <a className="cf-symbol" href={`/stocks/${p.symbol}`}>{p.symbol}</a>
              </td>
              <td style={{ textAlign: 'center' }}>
                <ProductBadge product={p.product} />
              </td>
              <td className="cf-num" style={{ textAlign: 'right', color: '#CBD5E1' }}>{p.qty}</td>
              <td className="cf-num" style={{ textAlign: 'right', color: '#94A3B8' }}>
                {p.avg_cost != null ? p.avg_cost.toFixed(2) : '--'}
              </td>
              <td className="cf-num" style={{ textAlign: 'right', color: '#E2E8F0' }}>
                {p.ltp != null ? p.ltp.toFixed(2) : <span style={{ color: '#334155' }}>N/A</span>}
              </td>
              {showInvested && (
                <td className="cf-num" style={{ textAlign: 'right', color: '#64748B' }}>
                  {p.invested != null ? formatInr(p.invested) : '--'}
                </td>
              )}
              <td className="cf-num" style={{ textAlign: 'right', color: '#94A3B8' }}>
                {p.current_value != null ? formatInr(p.current_value) : '--'}
              </td>
              <td style={{ textAlign: 'right' }}>
                <PnlCell val={p.unrealized_pnl} pct={p.unrealized_pnl_pct} />
              </td>
              {([
                { key: 'sl' as const, val: p.stop_loss, color: '#F97316', tip: 'Long stop loss from key levels' },
                { key: 't1' as const, val: p.target_1atr, color: '#22C55E', tip: '1 ATR target from key levels' },
                { key: 't2' as const, val: p.target_2atr, color: '#22C55E', tip: '2 ATR target from key levels' },
              ]).map(({ key, val, color, tip }) => (
                <td
                  key={key}
                  className="cf-num"
                  title={tip}
                  style={{ textAlign: 'right', color: val != null ? color : '#334155', whiteSpace: 'nowrap' }}
                >
                  {val != null ? `₹${val.toFixed(2)}` : '--'}
                </td>
              ))}
              <td style={{ textAlign: 'center' }}>
                <LabelBadge label={p.bull_run_label} />
              </td>
              <td className="cf-num" style={{ textAlign: 'right' }}>
                {p.bull_run_score != null
                  ? <span style={{
                      color: p.bull_run_score >= 60 ? '#22C55E'
                           : p.bull_run_score >= 35 ? '#F59E0B' : '#EF4444',
                    }}>{p.bull_run_score.toFixed(0)}</span>
                  : <span style={{ color: '#334155' }}>--</span>}
              </td>
              <td className="cf-num" style={{ textAlign: 'right', color: '#64748B' }}>
                {p.ml_bull_run_score?.toFixed(0) ?? '--'}
              </td>
              <td style={{ color: '#64748B', fontSize: 9.5 }}>{p.sector ?? '--'}</td>
              <td>
                <span style={{ fontSize: 9, fontWeight: 700, color: signalColor(p.key_signal) }}>
                  {p.key_signal ?? '--'}
                </span>
              </td>
              {showRemove && (
                <td style={{ whiteSpace: 'nowrap' }}>
                  {delSym === p.symbol ? (
                    <>
                      <button onClick={() => onConfirmDelete?.(p.symbol)} style={dangerBtn}>
                        {deleting ? '...' : 'Confirm'}
                      </button>
                      <button onClick={() => onCancelDelete?.()} style={ghostBtn}>Cancel</button>
                    </>
                  ) : (
                    <button onClick={() => onAskDelete?.(p.symbol)} style={ghostBtn}>Remove</button>
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function isMtfPosition(p: BrokerPositionRow): boolean {
  const tokens = [p.product, p.segment].map(v => String(v ?? '').toUpperCase())
  return tokens.some(t => t.includes('MTF'))
}

function positionMix(rows: BrokerPositionRow[]): string {
  const mtf = rows.filter(isMtfPosition).length
  const fno = rows.length - mtf
  return [mtf ? `${mtf} MTF` : '', fno ? `${fno} F&O` : ''].filter(Boolean).join(' · ')
}

function buildUnifiedHoldings(holdings: Position[], openPositions: BrokerPositionRow[]) {
  const mtfPositions = openPositions.filter(isMtfPosition)
  const usedMtf = new Set<BrokerPositionRow>()
  const rows: Position[] = holdings.map(h => {
    const match = mtfPositions.find(p => (
      !usedMtf.has(p)
      && p.symbol.toUpperCase() === h.symbol.toUpperCase()
      && Math.abs((Number(p.qty) || 0) - (Number(h.qty) || 0)) < 1e-6
      && Math.abs((Number(p.avg_cost) || 0) - (Number(h.avg_cost) || 0)) < 0.01
    ))
    if (match) {
      usedMtf.add(match)
      return { ...h, product: 'MTF' }
    }
    return { ...h, product: 'Cash' }
  })

  // MTF positions not already represented by an identical holding row are
  // added so no broker's financed position is dropped from the unified book.
  for (const p of mtfPositions) {
    if (usedMtf.has(p)) continue
    const qty = Number(p.qty) || 0
    const avg = Number(p.avg_cost) || 0
    const ltp = Number(p.ltp) || 0
    const invested = qty * avg
    const cv = ltp > 0 ? qty * ltp : invested
    const pnl = Number.isFinite(Number(p.pnl)) ? Number(p.pnl) : cv - invested
    const pct = invested > 0 ? (pnl / invested) * 100 : null
    rows.push({
      symbol: p.symbol, qty, avg_cost: avg, invested, ltp, current_value: cv,
      unrealized_pnl: pnl, unrealized_pnl_pct: pct, sector: null,
      bull_run_label: null, bull_run_score: null, ml_bull_run_score: null,
      ml_label: null, ann_score_30d: null, corp_confidence: null,
      rotation_signal: null, key_signal: null, stop_loss: null,
      target_1atr: null, target_2atr: null, first_bought: p.last_synced ?? null,
      product: 'MTF',
    })
  }

  return {
    rows,
    cashCount: rows.filter(r => r.product === 'Cash').length,
    mtfCount: rows.filter(r => r.product === 'MTF').length,
  }
}

function FnoPositionsCard({ rows }: { rows: BrokerPositionRow[] }) {
  return (
    <div className="cf-panel" style={{ marginTop: 10 }}>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap',
        padding: '7px 12px', borderBottom: '1px solid #1E2332', fontSize: 10,
      }}>
        <span style={{ color: '#93C5FD', fontSize: 9.5, fontWeight: 700, letterSpacing: 1.4 }}>
          F&amp;O POSITIONS — {rows.length}
        </span>
        <span style={{ color: '#64748B' }}>Open derivative positions</span>
      </div>
      <div style={{ overflowX: 'auto' }}>
        <table className="cf-table" style={{ minWidth: 720 }}>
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

function BrokerGizmo({
  broker, order, onOpen,
}: {
  broker: BrokerPortfolio
  order: number
  onOpen: () => void
}) {
  const unified = buildUnifiedHoldings(broker.positions, broker.open_positions)
  const fnoCount = broker.open_positions.filter(p => !isMtfPosition(p)).length
  const code = broker.short_code ? `${brokerShort(broker.provider)} · ${broker.short_code}` : brokerShort(broker.provider)
  const a = broker.analytics
  const pnl = a.unrealized_pnl ?? 0
  const pnlPct = a.unrealized_pnl_pct ?? 0
  const positive = pnl >= 0
  const rowsByValue = unified.rows.slice().sort((x, y) => (y.current_value ?? 0) - (x.current_value ?? 0))
  const top = rowsByValue.slice(0, 3)
  const totalValue = rowsByValue.reduce((sum, r) => sum + (r.current_value ?? 0), 0) || a.current_value || 1
  return (
    <div
      data-testid={`broker-gizmo-${broker.account_key || broker.provider}`}
      style={{
        border: '1px solid #1E2332', borderRadius: 6, background: '#0A0D14',
        padding: 10, display: 'flex', flexDirection: 'column', gap: 8, minWidth: 0,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <BrokerLogo provider={broker.provider} size={20} />
        <div style={{ minWidth: 0 }}>
          <div style={{ color: '#E2E8F0', fontWeight: 700, fontSize: 11 }}>
            <span style={{ color: '#475569', marginRight: 5 }}>#{order}</span>{code}
          </div>
          <div style={{ color: '#64748B', fontSize: 9 }}>{broker.display_name || broker.provider}</div>
        </div>
        <span style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 6 }}>
          {broker.active && (
            <span style={{
              border: '1px solid #22C55E55', background: '#22C55E18', color: '#22C55E',
              borderRadius: 3, padding: '1px 5px', fontSize: 8.5, fontWeight: 700, letterSpacing: 0.5,
            }}>
              LAST CONNECTED
            </span>
          )}
          <button
            className="cf-btn"
            onClick={onOpen}
            style={{ border: '1px solid #1E3A5F', color: '#60A5FA', fontSize: 9.5, padding: '2px 7px' }}
          >
            Open book →
          </button>
        </span>
      </div>

      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, flexWrap: 'wrap' }}>
        <span style={{ color: '#E2E8F0', fontSize: 18, fontWeight: 700 }}>{formatInr(a.current_value)}</span>
        <span style={{ color: positive ? '#22C55E' : '#EF4444', fontSize: 10.5, fontWeight: 700 }}>
          {formatSignedInr(pnl)} ({pnlPct >= 0 ? '+' : ''}{pnlPct.toFixed(2)}%)
        </span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: 6 }}>
        {[
          { label: 'Invested', value: formatInr(a.total_invested) },
          { label: 'Holdings', value: String(unified.rows.length) },
          { label: 'Cash / MTF', value: `${unified.cashCount} / ${unified.mtfCount}` },
          { label: 'F&O', value: String(fnoCount) },
        ].map(item => (
          <div key={item.label} style={{ background: '#0F1420', border: '1px solid #1A2232', borderRadius: 4, padding: '5px 6px' }}>
            <div style={{ color: '#64748B', fontSize: 8.5, letterSpacing: 0.5 }}>{item.label.toUpperCase()}</div>
            <div className="cf-num" style={{ color: '#CBD5E1', fontSize: 10.5, fontWeight: 700, marginTop: 2 }}>{item.value}</div>
          </div>
        ))}
      </div>

      {top.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <div style={{ color: '#475569', fontSize: 8.5, letterSpacing: 0.7 }}>TOP HOLDINGS</div>
          {top.map(r => {
            const weight = ((r.current_value ?? 0) / totalValue) * 100
            return (
              <div key={`${r.symbol}-${r.product ?? 'Cash'}`} style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 9.5 }}>
                <span style={{ color: '#CBD5E1', width: 92, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {r.symbol}
                </span>
                <div style={{ flex: 1, height: 4, background: '#1E2332', borderRadius: 2, overflow: 'hidden' }}>
                  <div style={{ width: `${Math.min(100, Math.max(0, weight))}%`, height: 4, background: '#3B82F6' }} />
                </div>
                <span className="cf-num" style={{ color: '#64748B', width: 60, textAlign: 'right' }}>{formatInr(r.current_value)}</span>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

function PortfolioDashboard({
  brokers, ledgerPositions, onOpen, onOpenLedger,
}: {
  brokers: BrokerPortfolio[]
  ledgerPositions: Position[]
  onOpen: (broker: BrokerPortfolio) => void
  onOpenLedger: () => void
}) {
  const ledgerValue = ledgerPositions.reduce((sum, p) => sum + (p.current_value ?? 0), 0)
  return (
    <div className="cf-panel" style={{ padding: 10, display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, flexWrap: 'wrap' }}>
        <span style={{ color: '#E2E8F0', fontSize: 11, fontWeight: 700, letterSpacing: 1.2 }}>
          PORTFOLIO DASHBOARD
        </span>
        <span style={{ color: '#64748B', fontSize: 9.5 }}>
          Independent broker accounts in connection sequence · open a gizmo to inspect its holdings
        </span>
      </div>

      {brokers.length > 0 ? (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(310px, 1fr))', gap: 10 }}>
          {brokers.map((b, idx) => (
            <BrokerGizmo
              key={b.account_key || b.provider}
              broker={b}
              order={idx + 1}
              onOpen={() => onOpen(b)}
            />
          ))}
        </div>
      ) : (
        <div style={{ padding: '16px 6px', color: '#64748B', fontSize: 10.5, textAlign: 'center' }}>
          No broker accounts connected yet. Connect a broker in{' '}
          <a href="/settings" style={{ color: '#60A5FA' }}>Settings → Broker Integration</a> to see independent account gizmos here.
        </div>
      )}

      <div style={{
        borderTop: '1px solid #1E2332', paddingTop: 8, display: 'flex', alignItems: 'center',
        gap: 10, flexWrap: 'wrap', color: '#64748B', fontSize: 9.5,
      }}>
        <span>
          <b style={{ color: '#94A3B8' }}>Manual ledger / CSV import</b>
          {ledgerPositions.length > 0
            ? ` — ${ledgerPositions.length} manually tracked position${ledgerPositions.length !== 1 ? 's' : ''} · ${formatInr(ledgerValue)}`
            : ' — optional fallback for brokers without API/MCP (e.g. SBIcap) or manual lots'}
        </span>
        <button
          className="cf-btn"
          onClick={onOpenLedger}
          style={{ border: '1px solid #334155', color: '#94A3B8', fontSize: 9.5, padding: '2px 8px' }}
        >
          Open manual ledger
        </button>
      </div>
    </div>
  )
}

// ── Page ──────────────────────────────────────────────────────────────────────

export function PortfolioPage() {
  const qc = useQueryClient()

  const { data, isLoading, error } = useQuery<Portfolio>({
    queryKey:      ['portfolio'],
    queryFn:       fetchPortfolio,
    staleTime:     60_000,
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  })

  // Active tab: a connected broker book, or the manual ledger.
  const [activeTab, setActiveTab] = useState<string | null>(null)
  const [showAnalytics, setShowAnalytics] = useState(false)

  // Ledger form state
  const [txnAction, setTxnAction] = useState<'BUY' | 'SELL'>('BUY')
  const [symbol,    setSymbol]    = useState('')
  const [qty,       setQty]       = useState('')
  const [price,     setPrice]     = useState('')
  const [txnDate,   setTxnDate]   = useState('')
  const [formMsg,   setFormMsg]   = useState('')
  const [formErr,   setFormErr]   = useState('')

  // Delete confirm / transactions / CSV import
  const [delSym, setDelSym] = useState<string | null>(null)
  const [showTxns, setShowTxns] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const brokerFileRef = useRef<HTMLInputElement>(null)
  const [importResult, setImportResult] = useState<ImportResult | null>(null)
  const [importErr,    setImportErr]    = useState('')
  const [brokerMsg,    setBrokerMsg]    = useState('')
  const [brokerErr,    setBrokerErr]    = useState('')

  const mutation = useMutation({
    mutationFn: () => postTransaction(txnAction.toLowerCase() as 'buy' | 'sell', {
      symbol,
      qty:   parseFloat(qty),
      price: parseFloat(price),
      date:  txnDate || undefined,
    }),
    onSuccess: () => {
      setFormMsg(`${txnAction} ${symbol.toUpperCase()} recorded.`)
      setFormErr('')
      setSymbol(''); setQty(''); setPrice(''); setTxnDate('')
      qc.invalidateQueries({ queryKey: ['portfolio'] })
      qc.invalidateQueries({ queryKey: ['portfolio_transactions'] })
    },
    onError: (e: Error) => { setFormErr(e.message); setFormMsg('') },
  })

  const importMutation = useMutation({
    mutationFn: postImportCsv,
    onSuccess: (result) => {
      setImportResult(result)
      setImportErr('')
      if (result.imported > 0) {
        qc.invalidateQueries({ queryKey: ['portfolio'] })
        qc.invalidateQueries({ queryKey: ['portfolio_transactions'] })
      }
    },
    onError: (e: Error) => { setImportErr(e.message); setImportResult(null) },
  })

  const handleImportFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setImportResult(null); setImportErr('')
    importMutation.mutate(file)
  }

  // Broker export CSV import (formerly on the retired Broker page): first file
  // is holdings, optional second file is trades export.
  const handleBrokerImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? [])
    e.target.value = ''
    if (!files.length) return
    setBrokerMsg(''); setBrokerErr('')
    try {
      const form = new FormData()
      form.append('holdings_file', files[0])
      if (files[1]) form.append('trades_file', files[1])
      const r = await api.post('/broker/import-csv', form, { timeout: 0 })
      const d = (r.data ?? {}) as { message?: string; holdings_count?: number; trades_count?: number }
      setBrokerMsg(d.message || `Broker CSV imported (${d.holdings_count ?? 0} holdings, ${d.trades_count ?? 0} trades).`)
      qc.invalidateQueries({ queryKey: ['portfolio'] })
      qc.invalidateQueries({ queryKey: ['portfolio_transactions'] })
      qc.invalidateQueries({ queryKey: ['broker-status'] })
      qc.invalidateQueries({ queryKey: ['portfolio_risk'] })
      qc.invalidateQueries({ queryKey: ['portfolio_stress'] })
      qc.invalidateQueries({ queryKey: ['portfolio_factors'] })
      qc.invalidateQueries({ queryKey: ['portfolio_mc'] })
    } catch (err) {
      setBrokerErr(getApiErrorDetail(err, 'Broker CSV import failed'))
    }
  }

  const downloadTemplate = async () => {
    try {
      const r = await api.get('/portfolio/import/template', { responseType: 'blob' })
      const url = URL.createObjectURL(r.data as Blob)
      const link = document.createElement('a')
      link.href = url
      link.download = 'portfolio_import_template.csv'
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)
    } catch { /* download is best-effort */ }
  }

  const delMutation = useMutation({
    mutationFn: deletePosition,
    onSuccess:  () => { setDelSym(null); qc.invalidateQueries({ queryKey: ['portfolio'] }) },
  })

  const a = data?.analytics
  const allPositions = data?.positions ?? []
  const brokerTabs = data?.brokers ?? []
  const ledger = data?.ledger ?? {
    provider: 'ledger',
    display_name: 'Ledger',
    active: false,
    holdings_count: allPositions.length,
    positions_count: 0,
    analytics: data?.analytics as Analytics,
    positions: allPositions,
    open_positions: [],
  }
  const ledgerPos = ledger?.positions ?? []
  const brokerTabKey = (b: BrokerPortfolio) => b.account_key || b.provider
  const tabIds = ['dashboard', ...brokerTabs.map(brokerTabKey), 'ledger']
  const resolvedTab = activeTab && tabIds.includes(activeTab) ? activeTab : 'dashboard'
  const activeBroker = resolvedTab === 'dashboard' ? undefined : brokerTabs.find(b => brokerTabKey(b) === resolvedTab)
  const activeLabel = activeBroker
    ? `${brokerShort(activeBroker.provider)}${activeBroker.short_code ? ` · ${activeBroker.short_code}` : ''}`
    : (resolvedTab === 'ledger' ? 'Ledger' : 'Dashboard')
  const activePositions = activeBroker ? activeBroker.positions : ledgerPos
  const activeOpenPositions = activeBroker ? activeBroker.open_positions : []
  const unifiedHoldings = activeBroker
    ? buildUnifiedHoldings(activePositions, activeOpenPositions)
    : { rows: ledgerPos, cashCount: ledgerPos.length, mtfCount: 0 }
  const fnoPositions = activeBroker
    ? activeOpenPositions.filter(p => !isMtfPosition(p))
    : []

  const pnlPositive = (a?.unrealized_pnl ?? 0) >= 0
  const pnlColor    = pnlPositive ? '#22C55E' : '#EF4444'
  const formReady = !!symbol.trim() && parseFloat(qty) > 0 && parseFloat(price) > 0

  const activePnl = activeBroker ? activeBroker.analytics.unrealized_pnl : 0
  const activePnlPct = activeBroker ? activeBroker.analytics.unrealized_pnl_pct : 0

  return (
    <div style={{ maxWidth: 1360 }}>

      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 12, marginBottom: 8 }}>
        <h1 style={{ color: '#E2E8F0', fontSize: 16, fontWeight: 700, letterSpacing: 3, margin: 0 }}>
          PORTFOLIO
        </h1>
        <span style={{ color: '#475569', fontSize: 10 }}>
          Separate broker books · combined summary · intelligence overlay refreshes on sync
        </span>
      </div>

      <BrokerSyncBar />

      {/* Combined summary across every connected broker + ledger */}
      {a && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 8, marginBottom: 10 }}>
          <Kpi
            label="TOTAL INVESTED"
            value={formatInr(a.total_invested)}
            sub={`${a.num_positions} position${a.num_positions !== 1 ? 's' : ''}${brokerTabs.length ? ` · ${brokerTabs.length} broker${brokerTabs.length > 1 ? 's' : ''}` : ''}`}
          />
          <Kpi label="CURRENT VALUE" value={formatInr(a.current_value)} />
          <Kpi
            label="UNREALIZED P&L"
            value={formatSignedInr(a.unrealized_pnl)}
            color={pnlColor}
            sub={`${pnlPositive ? '+' : ''}${a.unrealized_pnl_pct.toFixed(2)}%`}
          />
          <Kpi
            label="AVG BULL SCORE"
            value={a.avg_bull_run_score.toFixed(1)}
            color={a.avg_bull_run_score >= 60 ? '#22C55E' : a.avg_bull_run_score >= 35 ? '#F59E0B' : '#EF4444'}
            sub={Object.entries(a.label_distribution)
              .sort(([, x], [, y]) => y - x)
              .slice(0, 2)
              .map(([l, n]) => `${n} ${l.replace('_', ' ')}`)
              .join(' · ') || 'no labels'}
          />
          <Kpi
            label="BROKERS"
            value={String(brokerTabs.length)}
            sub={brokerTabs.length
              ? brokerTabs.map(b => `${brokerShort(b.provider)} ${b.holdings_count}`).join(' · ')
              : 'ledger only'}
          />
        </div>
      )}

      {/* First tab is the dashboard; each connected account gets its own book tab. */}
      <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
        <div role="tablist" aria-label="Portfolio books" style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
          <button
            role="tab"
            aria-selected={resolvedTab === 'dashboard'}
            className="cf-tab"
            onClick={() => setActiveTab('dashboard')}
          >
            <span className="cf-tile">D</span>
            <span>Dashboard</span>
            <span className="cf-count">{brokerTabs.length}</span>
          </button>
          {brokerTabs.map(b => {
            const tabKey = brokerTabKey(b)
            return (
              <button
                key={tabKey}
                role="tab"
                aria-selected={resolvedTab === tabKey}
                className="cf-tab"
                onClick={() => setActiveTab(tabKey)}
              >
                <BrokerLogo provider={b.provider} size={16} />
                <span>{brokerShort(b.provider)}</span>
                {b.short_code && (
                  <span style={{ color: '#93C5FD', fontSize: 9.5, fontWeight: 700 }}>{b.short_code}</span>
                )}
                <span className="cf-count">{b.holdings_count}</span>
                {(b.open_positions?.length ?? 0) > 0 && (
                  <span className="cf-count" style={{ color: '#93C5FD' }}>{positionMix(b.open_positions ?? [])}</span>
                )}
              </button>
            )
          })}
        </div>
        <span style={{ color: '#475569', fontSize: 9.5, paddingBottom: 6 }}>
          {brokerTabs.length > 0
            ? `${brokerTabs.length} connected account${brokerTabs.length !== 1 ? 's' : ''} · dashboard first · books kept separate`
            : 'Dashboard · connect a broker to add account books'}
        </span>
      </div>

      {isLoading && (
        <div className="cf-panel" style={{ padding: 24, color: '#64748B', fontSize: 11 }}>
          Loading portfolio...
        </div>
      )}
      {error && (
        <div className="cf-panel" style={{ padding: 16, color: '#EF4444', fontSize: 11 }}>
          Error loading portfolio.
        </div>
      )}

      {!isLoading && !error && resolvedTab === 'dashboard' && (
        <PortfolioDashboard
          brokers={brokerTabs}
          ledgerPositions={ledgerPos}
          onOpen={b => setActiveTab(brokerTabKey(b))}
          onOpenLedger={() => setActiveTab('ledger')}
        />
      )}

      {!isLoading && !error && resolvedTab !== 'dashboard' && (
        <div className="cf-panel">
          {/* Active book header */}
          <div style={{
            display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap',
            padding: '7px 12px', borderBottom: '1px solid #1E2332', fontSize: 10,
          }}>
            <span style={{ color: '#E2E8F0', fontWeight: 700, letterSpacing: 0.4 }}>
              {activeLabel.toUpperCase()} BOOK
            </span>
            {activeBroker ? (
              <>
                <span style={{ color: '#64748B' }}>
                  Holdings <b className="cf-num" style={{ color: '#E2E8F0' }}>{unifiedHoldings.rows.length}</b>
                </span>
                <span style={{ color: '#64748B' }}>
                  <b className="cf-num" style={{ color: '#94A3B8' }}>{unifiedHoldings.cashCount}</b> Cash
                  <span style={{ color: '#475569' }}> · </span>
                  <b className="cf-num" style={{ color: unifiedHoldings.mtfCount ? '#F59E0B' : '#64748B' }}>{unifiedHoldings.mtfCount}</b> MTF
                </span>
                <span style={{ color: '#64748B' }}>
                  Value <b className="cf-num" style={{ color: '#E2E8F0' }}>{formatInr(activeBroker.analytics.current_value)}</b>
                </span>
                <span style={{ color: '#64748B' }}>
                  P&amp;L{' '}
                  <b className="cf-num" style={{ color: activePnl >= 0 ? '#22C55E' : '#EF4444' }}>
                    {formatSignedInr(activePnl)} ({activePnlPct >= 0 ? '+' : ''}{activePnlPct.toFixed(2)}%)
                  </b>
                </span>
                <span style={{ color: '#64748B' }}>
                  F&amp;O positions{' '}
                  <b className="cf-num" style={{ color: fnoPositions.length ? '#93C5FD' : '#64748B' }}>
                    {fnoPositions.length}
                  </b>
                </span>
                {activeBroker.active && (
                  <span style={{ color: '#22C55E', fontSize: 9, fontWeight: 700 }}>LAST CONNECTED</span>
                )}
              </>
            ) : (
              <>
                <span style={{ color: '#64748B' }}>
                  Positions <b className="cf-num" style={{ color: '#E2E8F0' }}>{ledgerPos.length}</b>
                </span>
                <span style={{ color: '#64748B' }}>Manual transactions + CSV import</span>
              </>
            )}
          </div>

          {activeBroker ? (
            <>
              {unifiedHoldings.rows.length > 0 ? (
                <PortfolioPositionsTable rows={unifiedHoldings.rows} />
              ) : (
                <div style={{ padding: '18px 12px', color: '#64748B', fontSize: 10.5 }}>
                  No holdings synced for {activeLabel} yet. Use "Sync Holdings + Trades" above to pull this broker's book.
                </div>
              )}
            </>
          ) : (
            <>
              {/* Ledger toolbar: add transaction + CSV import + transactions toggle */}
              <div style={{ padding: '8px 12px', borderBottom: '1px solid #1E2332', display: 'flex', flexDirection: 'column', gap: 7 }}>
                <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                  {(['BUY', 'SELL'] as const).map(act => (
                    <button key={act} onClick={() => setTxnAction(act)} className="cf-btn" style={{
                      border:      `1px solid ${act === 'BUY' ? '#22C55E' : '#EF4444'}`,
                      background:  txnAction === act ? (act === 'BUY' ? '#22C55E22' : '#EF444422') : 'transparent',
                      color:       act === 'BUY' ? '#22C55E' : '#EF4444',
                    }}>{act}</button>
                  ))}
                  <input
                    className="cf-input" placeholder="SYMBOL" aria-label="Transaction symbol"
                    value={symbol} onChange={e => setSymbol(e.target.value.toUpperCase())}
                    style={{ width: 100 }}
                  />
                  <input
                    className="cf-input" placeholder="Qty" aria-label="Transaction quantity"
                    type="number" min="0" step="1" value={qty}
                    onChange={e => setQty(e.target.value)} style={{ width: 68 }}
                  />
                  <input
                    className="cf-input" placeholder="Price (Rs)" aria-label="Transaction price"
                    type="number" min="0" step="0.01" value={price}
                    onChange={e => setPrice(e.target.value)} style={{ width: 92 }}
                  />
                  <input
                    className="cf-input" type="date" aria-label="Transaction date"
                    value={txnDate} onChange={e => setTxnDate(e.target.value)}
                    style={{ width: 124, colorScheme: 'dark' }}
                  />
                  <button
                    className="cf-btn" onClick={() => mutation.mutate()} disabled={!formReady || mutation.isPending}
                    style={{
                      border: '1px solid #22C55E',
                      color: formReady && !mutation.isPending ? '#22C55E' : '#334155',
                    }}
                  >
                    {mutation.isPending ? 'Saving...' : 'Record'}
                  </button>
                  {formMsg && <span style={{ color: '#22C55E', fontSize: 10 }}>{formMsg}</span>}
                  {formErr && <span style={{ color: '#EF4444', fontSize: 10 }}>{formErr}</span>}

                  <span style={{ marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <input ref={fileInputRef} type="file" accept=".csv" onChange={handleImportFile} style={{ display: 'none' }} />
                    <input ref={brokerFileRef} data-testid="broker-csv-input" type="file" accept=".csv" multiple onChange={handleBrokerImport} style={{ display: 'none' }} />
                    <button
                      className="cf-btn" onClick={() => fileInputRef.current?.click()} disabled={importMutation.isPending}
                      style={{ border: '1px solid #3B82F6', color: importMutation.isPending ? '#334155' : '#60A5FA' }}
                    >
                      {importMutation.isPending ? 'Importing...' : 'Import CSV'}
                    </button>
                    <button
                      className="cf-btn" data-testid="broker-csv-btn" onClick={() => brokerFileRef.current?.click()}
                      title="Upload broker export CSV: holdings first, optional trades second"
                      style={{ border: '1px solid #334155', color: '#94A3B8' }}
                    >
                      Broker export CSV
                    </button>
                    {brokerMsg && <span style={{ color: '#22C55E', fontSize: 10 }}>{brokerMsg}</span>}
                    {brokerErr && <span style={{ color: '#EF4444', fontSize: 10 }}>{brokerErr}</span>}
                    <button
                      type="button" onClick={downloadTemplate}
                      style={{
                        background: 'transparent', border: 'none', padding: 0, cursor: 'pointer',
                        color: '#64748B', fontSize: 10, textDecoration: 'underline',
                      }}
                    >
                      Download template
                    </button>
                    <button
                      className="cf-btn" style={{ border: '1px solid #334155', color: '#94A3B8' }}
                      onClick={() => setShowTxns(v => !v)}
                    >
                      {showTxns ? 'Hide transactions' : 'Show transactions'}
                    </button>
                  </span>
                </div>

                {importResult && (
                  <div style={{
                    padding: '6px 10px', borderRadius: 4, fontSize: 10,
                    background: importResult.skipped > 0 ? '#F59E0B11' : '#22C55E11',
                    border: `1px solid ${importResult.skipped > 0 ? '#F59E0B44' : '#22C55E44'}`,
                  }}>
                    <div style={{ color: importResult.imported > 0 ? '#22C55E' : '#94A3B8', fontWeight: 700 }}>
                      Imported {importResult.imported} transaction{importResult.imported !== 1 ? 's' : ''}
                      {importResult.skipped > 0 && `, skipped ${importResult.skipped} row${importResult.skipped !== 1 ? 's' : ''}`}
                    </div>
                    {importResult.errors.length > 0 && (
                      <ul style={{ margin: '4px 0 0', paddingLeft: 16, color: '#F59E0B' }}>
                        {importResult.errors.slice(0, 8).map((e, i) => (
                          <li key={i}>Row {e.row}: {e.reason}</li>
                        ))}
                        {importResult.errors.length > 8 && (
                          <li style={{ color: '#64748B' }}>+{importResult.errors.length - 8} more</li>
                        )}
                      </ul>
                    )}
                  </div>
                )}
                {importErr && <div style={{ color: '#EF4444', fontSize: 10 }}>{importErr}</div>}
              </div>

              {ledgerPos.length > 0 ? (
                <PortfolioPositionsTable
                  rows={unifiedHoldings.rows}
                  showInvested
                  showRemove
                  delSym={delSym}
                  onAskDelete={s => setDelSym(s)}
                  onConfirmDelete={s => delMutation.mutate(s)}
                  onCancelDelete={() => setDelSym(null)}
                  deleting={delMutation.isPending}
                />
              ) : (
                <div style={{ padding: '18px 12px', color: '#64748B', fontSize: 10.5 }}>
                  No ledger positions yet. Record a transaction above or import a CSV — broker books stay separate.
                </div>
              )}
              {showTxns && (
                <div style={{ padding: '0 12px 12px' }}>
                  <TransactionHistory />
                </div>
              )}
            </>
          )}
        </div>
      )}

      {!isLoading && !error && activeBroker && fnoPositions.length > 0 && (
        <FnoPositionsCard rows={fnoPositions} />
      )}

      {/* Risk / stress / sector analytics — collapsed by default */}
      {!isLoading && !error && allPositions.length > 0 && (
        <div style={{ marginTop: 10 }}>
          <button
            className="cf-btn" style={{ border: '1px solid #334155', color: '#94A3B8' }}
            onClick={() => setShowAnalytics(v => !v)} aria-expanded={showAnalytics}
          >
            {showAnalytics ? 'Hide risk & analytics ▴' : 'Show risk & analytics ▾'}
          </button>
          {showAnalytics && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16, marginTop: 10 }}>
              {(a?.sector_concentration ?? []).length > 0 && (
                <div className="cf-panel-box" style={{ padding: 14 }}>
                  <div style={{ color: '#94A3B8', fontSize: 11, fontWeight: 700, letterSpacing: 2, marginBottom: 10 }}>
                    SECTOR CONCENTRATION (ALL BOOKS)
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {a!.sector_concentration.map(s => (
                      <div key={s.sector}>
                        <div style={{
                          display: 'flex', justifyContent: 'space-between',
                          fontSize: 10, color: '#94A3B8', marginBottom: 3,
                        }}>
                          <span>{s.sector || 'Unknown'}</span>
                          <span style={{ color: '#64748B' }}>Rs {s.value.toFixed(0)} — {s.pct}%</span>
                        </div>
                        <div style={{ height: 5, background: '#1E2332', borderRadius: 3 }}>
                          <div style={{
                            width: `${s.pct}%`, height: 5, borderRadius: 3,
                            background: '#3B82F6', transition: 'width 0.5s',
                          }} />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
              {allPositions.length >= 2 && <RiskPanel />}
              {allPositions.length >= 1 && <StressPanel />}
              {allPositions.length >= 1 && <FactorPanel />}
              {allPositions.length >= 2 && <MonteCarloPanel />}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

// ── Transaction history sub-panel ─────────────────────────────────────────────

type TxnRow = { date: string; symbol: string; action: string; qty: number; price: number; notes: string }

function TransactionHistory() {
  const { data, isLoading } = useQuery<{ transactions: TxnRow[]; count: number }>({
    queryKey: ['portfolio_transactions'],
    queryFn: async () => {
      try {
        return (await api.get<{ transactions: TxnRow[]; count: number }>('/portfolio/transactions')).data
      } catch (err) {
        throw new Error(getApiErrorDetail(err, 'Failed'))
      }
    },
    staleTime: 30_000,
  })

  if (isLoading) return (
    <div style={{
      background: '#141720', border: '1px solid #1E2332', borderRadius: 6, padding: 16, marginBottom: 20,
      color: '#64748B', fontSize: 11,
    }}>Loading transactions...</div>
  )

  const txns = (data?.transactions ?? []).slice().reverse()

  return (
    <div style={{
      background: '#141720', border: '1px solid #1E2332',
      borderRadius: 6, padding: 16, marginBottom: 20,
    }}>
      <div style={{ color: '#94A3B8', fontSize: 11, fontWeight: 700, letterSpacing: 2, marginBottom: 12 }}>
        TRANSACTION HISTORY — {data?.count ?? 0} ENTRIES
      </div>
      <div style={{ overflowY: 'auto', maxHeight: 280 }}>
        <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ borderBottom: '1px solid #1E2332', color: '#64748B', fontSize: 10 }}>
              <th style={th}>Date</th>
              <th style={th}>Symbol</th>
              <th style={th}>Action</th>
              <th style={{ ...th, textAlign: 'right' }}>Qty</th>
              <th style={{ ...th, textAlign: 'right' }}>Price</th>
              <th style={{ ...th, textAlign: 'right' }}>Value</th>
              <th style={th}>Notes</th>
            </tr>
          </thead>
          <tbody>
            {txns.map((t, i) => {
              const isBuy = t.action === 'BUY'
              const c = isBuy ? '#22C55E' : '#EF4444'
              return (
                <tr key={i} style={{ borderBottom: '1px solid #1E233220' }}>
                  <td style={{ ...td, color: '#64748B' }}>{t.date}</td>
                  <td style={{ ...td, color: '#E2E8F0', fontWeight: 600 }}>{t.symbol}</td>
                  <td style={td}>
                    <span style={{
                      color: c, border: `1px solid ${c}`, background: c + '22',
                      borderRadius: 3, padding: '0 6px', fontSize: 9, fontWeight: 700,
                    }}>
                      {t.action}
                    </span>
                  </td>
                  <td style={{ ...td, textAlign: 'right', color: '#94A3B8' }}>{t.qty}</td>
                  <td style={{ ...td, textAlign: 'right', color: '#94A3B8' }}>
                    {Number(t.price).toFixed(2)}
                  </td>
                  <td style={{ ...td, textAlign: 'right', color: '#64748B' }}>
                    {(t.qty * t.price).toFixed(0)}
                  </td>
                  <td style={{ ...td, color: '#475569', fontSize: 10 }}>{t.notes || ''}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ── Portfolio Risk panel (Phase R1: VaR / ES / component risk) ────────────────

function riskFmt(v: number | null | undefined): string {
  if (v == null) return '--'
  return v >= 1000 ? `Rs ${(v / 1000).toFixed(1)}K` : `Rs ${v.toFixed(0)}`
}

function RiskPanel() {
  const qc = useQueryClient()

  const { data, isLoading, error } = useQuery<RiskData>({
    queryKey: ['portfolio_risk'],
    queryFn: async () => {
      try {
        return (await api.get<RiskData>('/risk/portfolio')).data
      } catch (err) {
        const status = failureStatus(err)
        if (status === 404 || status === 422) throw new Error('NO_DATA')
        throw new Error('Failed to load risk data')
      }
    },
    staleTime: 5 * 60_000,
    retry: false,
    refetchOnWindowFocus: false,
  })

  const refresh = useMutation({
    mutationFn: async () => {
      try {
        return (await api.post('/risk/refresh', undefined, { timeout: 60000 })).data
      } catch (err) {
        throw new Error(getApiErrorDetail(err, 'Risk refresh failed'))
      }
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['portfolio_risk'] }),
  })

  const s     = data?.snapshot
  const comps = (data?.components ?? []).filter(c => c.status === 'OK')
  const excl  = (data?.components ?? []).filter(c => c.status !== 'OK')
  const noData = (error as Error | null)?.message === 'NO_DATA'

  // % of portfolio value for color-coding VaR severity
  const varPct = s ? (s.var_hist_95_1d / s.portfolio_value) * 100 : 0
  const varColor = varPct > 3 ? '#EF4444' : varPct > 1.8 ? '#F59E0B' : '#22C55E'

  return (
    <div style={{
      background: '#141720', border: '1px solid #1E2332',
      borderRadius: 6, padding: 16, marginBottom: 20,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
        <div style={{ color: '#94A3B8', fontSize: 11, fontWeight: 700, letterSpacing: 2 }}>
          PORTFOLIO RISK — VaR / EXPECTED SHORTFALL
          {s && <span style={{ color: '#475569', fontWeight: 400, marginLeft: 10, letterSpacing: 0 }}>
            as of {s.run_date} · {s.common_days} trading days · 95%/99% confidence
          </span>}
        </div>
        <button
          onClick={() => refresh.mutate()}
          disabled={refresh.isPending}
          style={{ ...ghostBtn, borderColor: '#3B82F6', color: refresh.isPending ? '#334155' : '#3B82F6' }}
        >
          {refresh.isPending ? 'Computing...' : 'Refresh Risk'}
        </button>
      </div>

      {isLoading && <div style={{ color: '#64748B', fontSize: 11, padding: 12 }}>Loading risk data...</div>}

      {noData && !isLoading && (
        <div style={{ color: '#64748B', fontSize: 11, padding: 12 }}>
          No risk snapshot yet. Click <span style={{ color: '#3B82F6' }}>Refresh Risk</span> to compute
          VaR from current positions (needs 2+ positions with 60+ trading days of history).
        </div>
      )}
      {refresh.isError && (
        <div style={{ color: '#EF4444', fontSize: 10, padding: '0 0 8px' }}>{(refresh.error as Error).message}</div>
      )}

      {s && (
        <>
          {/* Headline risk cards */}
          <div style={{ display: 'flex', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
            <SummaryCard
              label="VaR 95% · 1 DAY"
              value={riskFmt(s.var_hist_95_1d)}
              color={varColor}
              sub={`${varPct.toFixed(2)}% of portfolio · param ${riskFmt(s.var_param_95_1d)}`}
            />
            <SummaryCard
              label="VaR 99% · 1 DAY"
              value={riskFmt(s.var_hist_99_1d)}
              color={varColor}
              sub={`10-day: ${riskFmt(s.var_hist_99_10d)} (sqrt-scaled)`}
            />
            <SummaryCard
              label="EXP. SHORTFALL 97.5%"
              value={riskFmt(s.es_hist_975_1d)}
              color="#F59E0B"
              sub={`ES 99%: ${riskFmt(s.es_hist_99_1d)} · avg loss beyond VaR`}
            />
            <SummaryCard
              label="ANNUALIZED VOL"
              value={`${s.vol_annualized_pct.toFixed(1)}%`}
              sub={s.beta_vs_nifty50_ew != null ? `beta ${s.beta_vs_nifty50_ew.toFixed(2)} vs NIFTY50 (EW)` : 'beta unavailable'}
            />
            <SummaryCard
              label="MAX DRAWDOWN (2Y)"
              value={`${s.max_drawdown_pct.toFixed(1)}%`}
              color={s.max_drawdown_pct < -25 ? '#EF4444' : s.max_drawdown_pct < -15 ? '#F59E0B' : '#E2E8F0'}
              sub="synthetic curve of current holdings"
            />
          </div>

          {/* Component risk: weight vs risk contribution */}
          {comps.length > 0 && (
            <div>
              <div style={{ color: '#64748B', fontSize: 10, letterSpacing: 1, marginBottom: 8 }}>
                RISK CONTRIBUTION BY POSITION (component VaR, Euler decomposition)
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
                {comps
                  .slice()
                  .sort((a, b) => (b.risk_contribution_pct ?? 0) - (a.risk_contribution_pct ?? 0))
                  .map(c => {
                    const rc = c.risk_contribution_pct ?? 0
                    const wt = c.weight_pct ?? 0
                    const hot = rc > wt * 1.35   // contributes disproportionate risk
                    return (
                      <div key={c.symbol}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, marginBottom: 3 }}>
                          <span style={{ color: '#E2E8F0', fontWeight: 600 }}>
                            {c.symbol}
                            <span style={{ color: '#475569', fontWeight: 400, marginLeft: 8 }}>{c.sector}</span>
                            {hot && <span style={{ color: '#F59E0B', marginLeft: 8 }}>risk-heavy</span>}
                          </span>
                          <span style={{ color: '#64748B' }}>
                            {riskFmt(c.component_var_95_1d)} · risk {rc.toFixed(1)}% vs weight {wt.toFixed(1)}%
                            · vol {c.standalone_vol_pct?.toFixed(0)}%
                          </span>
                        </div>
                        <div style={{ position: 'relative', height: 6, background: '#1E2332', borderRadius: 3 }}>
                          <div style={{
                            width: `${Math.min(rc, 100)}%`, height: 6, borderRadius: 3,
                            background: hot ? '#F59E0B' : '#3B82F6', transition: 'width 0.5s',
                          }} />
                          {/* weight marker for visual weight-vs-risk comparison */}
                          <div style={{
                            position: 'absolute', top: -2, left: `${Math.min(wt, 100)}%`,
                            width: 2, height: 10, background: '#94A3B8',
                          }} />
                        </div>
                      </div>
                    )
                  })}
              </div>
              <div style={{ color: '#475569', fontSize: 9, marginTop: 6 }}>
                Bar = share of portfolio risk · grey tick = capital weight. Bar past the tick = position adds more risk than capital.
              </div>
            </div>
          )}

          {/* Excluded symbols warning */}
          {excl.length > 0 && (
            <div style={{
              marginTop: 12, padding: '8px 12px', borderRadius: 4,
              border: '1px solid #F59E0B44', background: '#F59E0B11',
              color: '#F59E0B', fontSize: 10,
            }}>
              Excluded from risk math ({excl.length}): {excl.map(e =>
                `${e.symbol} (${e.status.replace('EXCLUDED_', '').replace('_', ' ').toLowerCase()})`
              ).join(', ')} — VaR understates true portfolio risk.
            </div>
          )}
        </>
      )}
    </div>
  )
}

// ── Stress scenario panel (Phase R2) ──────────────────────────────────────────

function StressPanel() {
  const qc = useQueryClient()

  const { data, isLoading, error } = useQuery<{ scenarios: StressScenario[] }>({
    queryKey: ['portfolio_stress'],
    queryFn: async () => {
      try {
        return (await api.get<{ scenarios: StressScenario[] }>('/risk/stress')).data
      } catch (err) {
        const status = failureStatus(err)
        if (status === 404 || status === 422) throw new Error('NO_DATA')
        throw new Error('Failed to load stress data')
      }
    },
    staleTime: 5 * 60_000,
    retry: false,
    refetchOnWindowFocus: false,
  })

  const refresh = useMutation({
    mutationFn: async () => {
      try {
        return (await api.post('/risk/stress/refresh', undefined, { timeout: 60000 })).data
      } catch (err) {
        throw new Error(getApiErrorDetail(err, 'Stress refresh failed'))
      }
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['portfolio_stress'] }),
  })

  const noData    = (error as Error | null)?.message === 'NO_DATA'
  const scenarios = data?.scenarios ?? []
  const hist = scenarios.filter(s => s.scenario_type === 'HISTORICAL')
  const hypo = scenarios.filter(s => s.scenario_type === 'HYPOTHETICAL')

  const pnlColor = (pct: number) =>
    pct < -25 ? '#EF4444' : pct < -12 ? '#F59E0B' : pct < 0 ? '#FBBF24' : '#22C55E'

  const ScenarioCard = ({ s }: { s: StressScenario }) => (
    <div style={{
      background: '#0A0D14', border: '1px solid #1E2332', borderRadius: 6,
      padding: '12px 14px', flex: '1 1 200px', minWidth: 190, maxWidth: 260,
    }}>
      <div style={{ color: '#94A3B8', fontSize: 10, fontWeight: 700, marginBottom: 2 }}>
        {s.scenario.replace(/_/g, ' ')}
      </div>
      <div style={{ color: '#475569', fontSize: 9, marginBottom: 8, minHeight: 22 }}>{s.label}</div>
      <div style={{ color: pnlColor(s.pnl_pct), fontSize: 22, fontWeight: 700 }}>
        {s.pnl_pct.toFixed(1)}%
      </div>
      <div style={{ color: '#64748B', fontSize: 9, marginTop: 4 }}>
        {riskFmt(Math.abs(s.pnl))} {s.pnl < 0 ? 'loss' : 'gain'}
        {s.worst_position && <> · worst: {s.worst_position} {s.worst_position_pct.toFixed(0)}%</>}
      </div>
      {(s.n_sector_basis > 0 || s.n_market_basis > 0) && s.scenario_type === 'HISTORICAL' && (
        <div style={{ color: '#F59E0B', fontSize: 9, marginTop: 3 }}>
          {s.n_sector_basis + s.n_market_basis} position(s) proxied (no history in window)
        </div>
      )}
    </div>
  )

  return (
    <div style={{
      background: '#141720', border: '1px solid #1E2332',
      borderRadius: 6, padding: 16, marginBottom: 20,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
        <div style={{ color: '#94A3B8', fontSize: 11, fontWeight: 700, letterSpacing: 2 }}>
          STRESS TESTING — CRISIS REPLAY &amp; SHOCK SCENARIOS
        </div>
        <button
          onClick={() => refresh.mutate()}
          disabled={refresh.isPending}
          style={{ ...ghostBtn, borderColor: '#3B82F6', color: refresh.isPending ? '#334155' : '#3B82F6' }}
        >
          {refresh.isPending ? 'Computing...' : 'Refresh Stress'}
        </button>
      </div>

      {isLoading && <div style={{ color: '#64748B', fontSize: 11, padding: 12 }}>Loading stress results...</div>}
      {noData && !isLoading && (
        <div style={{ color: '#64748B', fontSize: 11, padding: 12 }}>
          No stress results yet. Click <span style={{ color: '#3B82F6' }}>Refresh Stress</span> to replay
          2008 / 2013 / 2018 / 2020 crises and hypothetical shocks against current holdings.
        </div>
      )}
      {refresh.isError && (
        <div style={{ color: '#EF4444', fontSize: 10, padding: '0 0 8px' }}>{(refresh.error as Error).message}</div>
      )}

      {hist.length > 0 && (
        <>
          <div style={{ color: '#64748B', fontSize: 10, letterSpacing: 1, marginBottom: 8 }}>
            HISTORICAL REPLAY — actual holding returns over each crisis window
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 16 }}>
            {hist.map(s => <ScenarioCard key={s.scenario} s={s} />)}
          </div>
        </>
      )}
      {hypo.length > 0 && (
        <>
          <div style={{ color: '#64748B', fontSize: 10, letterSpacing: 1, marginBottom: 8 }}>
            HYPOTHETICAL SHOCKS — sector-level shock maps on current weights
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            {hypo.map(s => <ScenarioCard key={s.scenario} s={s} />)}
          </div>
        </>
      )}
    </div>
  )
}

// ── Factor decomposition panel (Phase R2) ─────────────────────────────────────

function FactorPanel() {
  const qc = useQueryClient()

  const { data, isLoading, error } = useQuery<FactorData>({
    queryKey: ['portfolio_factors'],
    queryFn: async () => {
      try {
        return (await api.get<FactorData>('/risk/factors')).data
      } catch (err) {
        const status = failureStatus(err)
        if (status === 404 || status === 422) throw new Error('NO_DATA')
        throw new Error('Failed to load factor data')
      }
    },
    staleTime: 5 * 60_000,
    retry: false,
    refetchOnWindowFocus: false,
  })

  const refresh = useMutation({
    mutationFn: async () => {
      try {
        return (await api.post('/risk/factors/refresh', undefined, { timeout: 60000 })).data
      } catch (err) {
        throw new Error(getApiErrorDetail(err, 'Factor refresh failed'))
      }
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['portfolio_factors'] }),
  })

  const noData = (error as Error | null)?.message === 'NO_DATA'
  const s      = data?.summary
  const hasPortfolio = (s?.n_positions_modeled ?? 0) > 0
  const exposures = (data?.exposures ?? [])
    .slice()
    .sort((a, b) => b.var_contribution_pct - a.var_contribution_pct)
    .slice(0, 10)
  const maxContrib = Math.max(...exposures.map(e => Math.abs(e.var_contribution_pct)), 1)

  return (
    <div style={{
      background: '#141720', border: '1px solid #1E2332',
      borderRadius: 6, padding: 16, marginBottom: 20,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
        <div style={{ color: '#94A3B8', fontSize: 11, fontWeight: 700, letterSpacing: 2 }}>
          FACTOR DECOMPOSITION — SYSTEMATIC vs STOCK-SPECIFIC RISK
          {s && <span style={{ color: '#475569', fontWeight: 400, marginLeft: 10, letterSpacing: 0 }}>
            {s.universe_size}-stock model · R² {(s.mean_daily_r2 * 100).toFixed(0)}% · {s.run_date}
          </span>}
        </div>
        <button
          onClick={() => refresh.mutate()}
          disabled={refresh.isPending}
          style={{ ...ghostBtn, borderColor: '#3B82F6', color: refresh.isPending ? '#334155' : '#3B82F6' }}
          title="Re-estimates the factor model over NIFTY 500 — takes up to a minute"
        >
          {refresh.isPending ? 'Estimating...' : 'Refresh Factors'}
        </button>
      </div>

      {isLoading && <div style={{ color: '#64748B', fontSize: 11, padding: 12 }}>Loading factor model...</div>}
      {noData && !isLoading && (
        <div style={{ color: '#64748B', fontSize: 11, padding: 12 }}>
          No factor model yet. Click <span style={{ color: '#3B82F6' }}>Refresh Factors</span> —
          estimates sector + momentum/size/value factor returns over the NIFTY 500.
        </div>
      )}
      {refresh.isError && (
        <div style={{ color: '#EF4444', fontSize: 10, padding: '0 0 8px' }}>{(refresh.error as Error).message}</div>
      )}

      {s && !hasPortfolio && !isLoading && (
        <div style={{ color: '#64748B', fontSize: 11, padding: 12 }}>
          Factor model estimated ({s.universe_size} stocks), but no holdings could be mapped
          into the factor universe yet.
        </div>
      )}

      {s && hasPortfolio && (
        <>
          <div style={{ display: 'flex', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
            <SummaryCard
              label="SYSTEMATIC SHARE"
              value={`${(s.systematic_share_pct ?? 0).toFixed(0)}%`}
              color={(s.systematic_share_pct ?? 0) > 85 ? '#3B82F6' : '#E2E8F0'}
              sub="of portfolio variance from common factors"
            />
            <SummaryCard
              label="SYSTEMATIC VOL"
              value={`${(s.systematic_vol_pct ?? 0).toFixed(1)}%`}
              sub="market/sector/style driven (annualized)"
            />
            <SummaryCard
              label="STOCK-SPECIFIC VOL"
              value={`${(s.idiosyncratic_vol_pct ?? 0).toFixed(1)}%`}
              sub="diversifiable idiosyncratic risk"
            />
          </div>

          <div style={{ color: '#64748B', fontSize: 10, letterSpacing: 1, marginBottom: 8 }}>
            TOP FACTOR CONTRIBUTIONS TO PORTFOLIO VARIANCE
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
            {exposures.map(e => (
              <div key={e.factor}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, marginBottom: 3 }}>
                  <span style={{ color: '#E2E8F0', fontWeight: 600 }}>
                    {e.factor.replace(/_/g, ' ')}
                    <span style={{
                      marginLeft: 8, fontSize: 8, fontWeight: 700, padding: '1px 5px', borderRadius: 3,
                      color: e.factor_type === 'STYLE' ? '#9575CD' : '#3B82F6',
                      border: `1px solid ${e.factor_type === 'STYLE' ? '#9575CD' : '#3B82F6'}44`,
                    }}>{e.factor_type}</span>
                  </span>
                  <span style={{ color: '#64748B' }}>
                    exposure {e.exposure.toFixed(2)} · {e.var_contribution_pct.toFixed(1)}% of variance
                  </span>
                </div>
                <div style={{ height: 5, background: '#1E2332', borderRadius: 3 }}>
                  <div style={{
                    width: `${Math.min(Math.abs(e.var_contribution_pct) / maxContrib * 100, 100)}%`,
                    height: 5, borderRadius: 3,
                    background: e.factor_type === 'STYLE' ? '#9575CD' : '#3B82F6',
                    transition: 'width 0.5s',
                  }} />
                </div>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  )
}

// ── Monte Carlo simulation panel (Phase R3) ───────────────────────────────────

const MC_PATH_CHOICES = [50_000, 100_000, 250_000]

function MonteCarloPanel() {
  const qc = useQueryClient()
  const [nPaths,  setNPaths]  = useState(100_000)
  const [horizon, setHorizon] = useState<1 | 10>(1)

  const { data, isLoading, error } = useQuery<McData>({
    queryKey: ['portfolio_mc'],
    queryFn: async () => {
      try {
        return (await api.get<McData>('/risk/simulate')).data
      } catch (err) {
        const status = failureStatus(err)
        if (status === 404 || status === 422) throw new Error('NO_DATA')
        throw new Error('Failed to load simulation results')
      }
    },
    staleTime: 5 * 60_000,
    retry: false,
    refetchOnWindowFocus: false,
  })

  const simulate = useMutation({
    mutationFn: async () => {
      try {
        return (await api.post('/risk/simulate', undefined, { params: { n_paths: nPaths }, timeout: 0 })).data
      } catch (err) {
        throw new Error(getApiErrorDetail(err, 'Simulation failed'))
      }
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['portfolio_mc'] }),
  })

  const noData = (error as Error | null)?.message === 'NO_DATA'
  const res  = (data?.results ?? []).find(r => r.horizon_days === horizon)
  const bins = (data?.distribution ?? []).filter(b => b.horizon_days === horizon)
  const maxCount = Math.max(...bins.map(b => b.count), 1)
  const varCut = res ? -res.mc_var_95 : 0   // P&L value at the VaR95 threshold

  return (
    <div style={{
      background: '#141720', border: '1px solid #1E2332',
      borderRadius: 6, padding: 16, marginBottom: 20,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12, flexWrap: 'wrap', gap: 8 }}>
        <div style={{ color: '#94A3B8', fontSize: 11, fontWeight: 700, letterSpacing: 2 }}>
          MONTE CARLO SIMULATION — CORRELATED P&amp;L DISTRIBUTION
          {res && <span style={{ color: '#475569', fontWeight: 400, marginLeft: 10, letterSpacing: 0 }}>
            {(res.n_paths / 1000).toFixed(0)}K paths · {res.run_date} · seeded (reproducible)
          </span>}
        </div>
        <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          <select
            value={nPaths}
            onChange={e => setNPaths(Number(e.target.value))}
            style={{ ...inp, width: 100, fontSize: 10, padding: '3px 6px' }}
          >
            {MC_PATH_CHOICES.map(n => <option key={n} value={n}>{n / 1000}K paths</option>)}
          </select>
          <button
            onClick={() => simulate.mutate()}
            disabled={simulate.isPending}
            style={{ ...ghostBtn, borderColor: '#22C55E', color: simulate.isPending ? '#334155' : '#22C55E' }}
          >
            {simulate.isPending ? 'Simulating...' : 'Run Simulation'}
          </button>
        </div>
      </div>

      {isLoading && <div style={{ color: '#64748B', fontSize: 11, padding: 12 }}>Loading simulation results...</div>}
      {noData && !isLoading && (
        <div style={{ color: '#64748B', fontSize: 11, padding: 12 }}>
          No simulation yet. Click <span style={{ color: '#22C55E' }}>Run Simulation</span> —
          generates correlated return paths (Ledoit-Wolf covariance, Cholesky, antithetic
          variates) and prices the full P&amp;L distribution. Takes ~5 seconds.
        </div>
      )}
      {simulate.isError && (
        <div style={{ color: '#EF4444', fontSize: 10, padding: '0 0 8px' }}>{(simulate.error as Error).message}</div>
      )}

      {res && (
        <>
          {/* Horizon toggle */}
          <div style={{ display: 'flex', gap: 6, marginBottom: 12 }}>
            {([1, 10] as const).map(h => (
              <button key={h} onClick={() => setHorizon(h)} style={{
                padding: '3px 12px', borderRadius: 3, fontSize: 10, cursor: 'pointer',
                border: `1px solid ${horizon === h ? '#22C55E' : '#1E2332'}`,
                background: horizon === h ? '#22C55E18' : 'transparent',
                color: horizon === h ? '#22C55E' : '#64748B',
                fontWeight: horizon === h ? 700 : 400,
              }}>{h} Day{h > 1 ? 's' : ''}</button>
            ))}
            <span style={{ color: '#475569', fontSize: 9, alignSelf: 'center', marginLeft: 6 }}>
              10-day figures are fully compounded paths, not sqrt-scaled
            </span>
          </div>

          {/* MC risk cards */}
          <div style={{ display: 'flex', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
            <SummaryCard
              label={`MC VaR 95% · ${horizon}D`}
              value={riskFmt(res.mc_var_95)}
              color="#F59E0B"
              sub={`${(res.mc_var_95 / res.portfolio_value * 100).toFixed(2)}% of portfolio`}
            />
            <SummaryCard
              label={`MC VaR 99% · ${horizon}D`}
              value={riskFmt(res.mc_var_99)}
              color="#EF4444"
              sub={`${(res.mc_var_99 / res.portfolio_value * 100).toFixed(2)}% of portfolio`}
            />
            <SummaryCard
              label={`MC ES 97.5% · ${horizon}D`}
              value={riskFmt(res.mc_es_975)}
              color="#EF4444"
              sub={`ES 99%: ${riskFmt(res.mc_es_99)}`}
            />
            <SummaryCard
              label="P&L RANGE (1-99 PCTL)"
              value={`${riskFmt(res.pnl_p01)} / +${riskFmt(res.pnl_p99)}`}
              sub={`std ${riskFmt(res.pnl_std)}`}
            />
          </div>

          {/* Distribution histogram */}
          {bins.length > 0 && (
            <div>
              <div style={{ color: '#64748B', fontSize: 10, letterSpacing: 1, marginBottom: 8 }}>
                SIMULATED P&amp;L DISTRIBUTION — red bins fall beyond the 95% VaR cut
              </div>
              <div style={{ display: 'flex', alignItems: 'flex-end', gap: 1, height: 110 }}>
                {bins.map((b, i) => {
                  const beyondVar = b.bin_right <= varCut
                  const positive  = b.bin_left >= 0
                  return (
                    <div
                      key={i}
                      title={`${riskFmt(b.bin_left)} to ${riskFmt(b.bin_right)}: ${b.count} paths`}
                      style={{
                        flex: 1,
                        height: `${Math.max(b.count / maxCount * 100, b.count > 0 ? 2 : 0)}%`,
                        background: beyondVar ? '#EF4444' : positive ? '#22C55E88' : '#3B82F688',
                        borderRadius: '2px 2px 0 0',
                      }}
                    />
                  )
                })}
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 9, color: '#475569', marginTop: 4 }}>
                <span>{riskFmt(bins[0]?.bin_left)}</span>
                <span>0</span>
                <span>+{riskFmt(bins[bins.length - 1]?.bin_right)}</span>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
