import { api } from './client'

export type RsiNifty = {
  date: string | null
  close: number | null
  sma200: number | null
  regime: string
}

export type SuspectDrop = {
  symbol: string
  date: string
  return_pct: number
  prev_close: number
  close: number
}

export type RsiCrossStatus = {
  loaded: boolean
  loaded_at: string | null
  db_path: string
  instruments: number
  active_symbols: number
  total_bars: number
  futures_bar_rows?: number | null
  futures_contract_rows?: number | null
  cash_symbols: number
  snapshot_rows: number
  latest_date: string | null
  source_fno_latest: string | null
  schema_version: string | null
  mode: string | null
  nifty: RsiNifty
  suspect_drops: SuspectDrop[]
  warnings: string[]
  errors: string[]
  last_error: string | null
}

export type RsiRow = {
  symbol: string
  slug: string
  universe: string
  sector: string
  theme: string
  timeframe: string
  date: string | null
  close: number | null
  change_1d_pct: number | null
  change_5d_pct: number | null
  volume: number | null
  volume_change_pct: number | null
  rsi: number | null
  rsi_ma: number | null
  rsi_gap: number | null
  rsi_change: number | null
  cross_up: boolean
  cross_dn: boolean
  signal: string
  signal_key: string
  trend: string
  trend_key: string
  last_cross: string
  bars_since_cross: number | null
  oi: number | null
  oi_change_pct: number | null
  oi_roll: boolean
  high_52w: number | null
  low_52w: number | null
  pos_52w: number | null
  nifty_regime: string
  nifty_close: number | null
  nifty_sma200: number | null
  bars_count: number
  live_used: boolean
}

export type RsiFilters = {
  q: string
  sector: string
  universe: string
  signal: string
  trend: string
  rsi_min: string
  rsi_max: string
  timeframe: string
  source: string
}

export type CashMeta = {
  missing: string[]
  warnings: string[]
  history_symbols: number
  live_symbols: number
  latest_date: string
  quote_time_display: string | null
  fetched_at_ist: string
  fetched_time_ist: string
  updated_at: string
  market_open: boolean
  status_text: string
  status_class: string
  refresh_seconds: number
  stale_quotes: boolean
}

export type RsiScreenerResponse = {
  rows: RsiRow[]
  total: number
  page: number
  pages: number
  per_page: number
  sort: string
  direction: string
  filters: RsiFilters
  source: string
  timeframe: string
  nifty: RsiNifty
  cash_meta: CashMeta | null
  fallback_notice: string | null
  info: RsiCrossStatus
}

export type DashboardAggregate = {
  instruments: number
  cross_up: number
  cross_dn: number
  above_ma: number
  below_ma: number
  oversold: number
  overbought: number
  nifty: RsiNifty
  latest_date: string | null
}

export type DashboardTab = { key: string; label: string; count: number }

export type RsiDashboardResponse = {
  info: RsiCrossStatus
  daily: DashboardAggregate
  weekly: DashboardAggregate
  nifty: RsiNifty
  signal_rows: RsiRow[]
  view: string
  view_spec: { label: string; tab: string; timeframe: string; signal: string; direction: string; order: string }
  view_total: number
  tabs: DashboardTab[]
  buckets: { oversold: number; low: number; high: number; overbought: number }
  below_pct: number
  above_pct: number
  weekly_below_pct: number
  weekly_above_pct: number
  weekly_total_ma: number
  saved_cards: Array<{ name: string; summary: string; url: string }>
  saved_total: number
  loaded_ist: string
  market_open: boolean
}

export type SavedScreen = {
  id: number
  user_id: string
  name: string
  query_string: string
  timeframe: string
  created_at: string
}

export type CashRowDisplay = {
  date: string
  close: string
  change_1d_pct: string
  change_5d_pct: string
  volume: string
  volume_change_pct: string
  rsi: string
  rsi_ma: string
  rsi_gap: string
  rsi_change: string
  signal: string
  signal_key: string
  trend: string
  trend_key: string
  last_cross: string
  bars_since_cross: number | null
  pos_52w: string
  range_52w_title: string
}

export type CashRowsResponse = {
  ok: boolean
  rows: Record<string, CashRowDisplay>
  refresh_seconds: number
  fetched_at_ist: string
  fetched_time_ist: string
  quote_time_display: string | null
  status_text: string
  status_class: string
  market_open: boolean
  warnings: string[]
  missing: string[]
  stale_quotes: boolean
  live_symbols: number
  history_symbols: number
}

export type CashPulse = {
  ok: boolean
  refresh_seconds: number
  market_open: boolean
  status_text: string
  status_class: string
  quote_time_display: string
  quote_time_ist: string
  fetched_time_ist: string
  latest_date: string
  live_symbols: number
  history_symbols: number
  cash_cross_up: number
  cash_cross_dn: number
  advancers: number
  decliners: number
  unchanged: number
  warnings: string[]
  stale_quotes: boolean
}

export type LiveQuote = {
  ltp: string
  change: string
  change_pct: string
  direction: string
  timestamp: string
  stale: boolean
}

export type LiveQuotesResponse = {
  ok: boolean
  quotes: Record<string, LiveQuote>
  missing: string[]
  fetched_at_ist: string
  fetched_time_ist: string
  updated_at: string
  market_open: boolean
  status_text: string
  status_class: string
  refresh_seconds: number
  warnings: string[]
  stale: boolean
}

export type SymbolDetailResponse = {
  ok: boolean
  record: {
    symbol: string
    slug: string
    universe: string
    sector: string
    theme: string
    industry: string
  }
  row: RsiRow
  timeframe: string
  recent_bars: Array<{
    date: string
    open: number
    high: number
    low: number
    close: number
    volume: number
    rsi: number | null
    rsi_ma: number | null
    cross_up: boolean
    cross_dn: boolean
    oi: number
    roll: boolean
    contract_expiry: string
  }>
  recent_crosses: Array<{
    date: string
    close: number
    rsi: number | null
    rsi_ma: number | null
    kind: string
    direction: string
  }>
  chart_svg: string
  chart_payload: { timeframe: string; bars: Array<Record<string, unknown>> }
  chart_legend: Record<string, unknown>
  chart_count: number
  bar_count: number
}

export type RsiLookup = {
  found: boolean
  symbol?: string
  slug?: string
  sector?: string
  theme?: string
  query?: string
}

export type ScreenerParams = {
  source?: string
  timeframe?: string
  q?: string
  sector?: string
  signal?: string
  trend?: string
  rsi_min?: string
  rsi_max?: string
  sort?: string
  dir?: string
  page?: number
  per_page?: number
}

const BASE = '/rsi-cross'

export const fetchRsiCrossStatus = (): Promise<RsiCrossStatus> =>
  api.get<RsiCrossStatus>(`${BASE}/status`).then(r => r.data)

export const fetchRsiCrossDashboard = (view: string): Promise<RsiDashboardResponse> =>
  api.get<RsiDashboardResponse>(`${BASE}/dashboard`, { params: { view } }).then(r => r.data)

export const fetchRsiCrossScreener = (params: ScreenerParams): Promise<RsiScreenerResponse> =>
  api.get<RsiScreenerResponse>(`${BASE}/screener`, { params }).then(r => r.data)

export const fetchRsiCrossScreens = (): Promise<SavedScreen[]> =>
  api.get<{ screens: SavedScreen[] }>(`${BASE}/screens`).then(r => r.data.screens ?? [])

export const createRsiCrossScreen = (payload: {
  name: string
  query_string: string
  timeframe: string
}): Promise<SavedScreen> =>
  api.post<SavedScreen>(`${BASE}/screens`, payload).then(r => r.data)

export const deleteRsiCrossScreen = (id: number): Promise<{ ok: boolean; id: number }> =>
  api.delete<{ ok: boolean; id: number }>(`${BASE}/screens/${id}`).then(r => r.data)

export const fetchRsiCrossSymbol = (slug: string, timeframe = '1D'): Promise<SymbolDetailResponse> =>
  api.get<SymbolDetailResponse>(`${BASE}/symbols/${encodeURIComponent(slug)}`, { params: { timeframe } }).then(r => r.data)

export const fetchRsiCrossCashRows = (): Promise<CashRowsResponse> =>
  api.get<CashRowsResponse>(`${BASE}/cash/rows`).then(r => r.data)

export const fetchRsiCrossCashPulse = (): Promise<CashPulse> =>
  api.get<CashPulse>(`${BASE}/cash/pulse`).then(r => r.data)

export const fetchRsiCrossLiveQuotes = (): Promise<LiveQuotesResponse> =>
  api.get<LiveQuotesResponse>(`${BASE}/live-quotes`).then(r => r.data)

export const lookupRsiCrossSymbol = (symbol: string): Promise<RsiLookup> =>
  api.get<RsiLookup>(`${BASE}/lookup`, { params: { symbol } }).then(r => r.data)

export async function downloadRsiCrossCsv(params: ScreenerParams): Promise<string> {
  const response = await api.get<Blob>(`${BASE}/export.csv`, { params, responseType: 'blob' })
  const disposition = String(response.headers?.['content-disposition'] ?? '')
  const match = disposition.match(/filename="?([^";]+)"?/i)
  const filename = match?.[1] || `rsi_cross_${params.timeframe || '1d'}.csv`
  const blob = response.data instanceof Blob ? response.data : new Blob([response.data as unknown as string])
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
  return filename
}
