import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createRsiCrossScreen, deleteRsiCrossScreen, downloadRsiCrossCsv,
  fetchRsiCrossLiveQuotes, fetchRsiCrossScreener, fetchRsiCrossScreens, fetchRsiCrossStatus,
  type LiveQuote, type RsiRow, type ScreenerParams,
} from '../../api/rsiCross'
import {
  Card, ErrorBox, LoadingBox, Pill, RC, RsiCrossHeader, WarningBanner,
  ageText, buttonStyle, changeColor, fmtNum, fmtPct, fmtVol, inputStyle, savedSummary, signalColor,
  suspectMap, suspectTitle, tableHeaderButtonStyle, useEquityMarketOpen,
} from './shared'

const SIGNAL_OPTIONS = [
  ['all', 'All signals'], ['cross_up', 'Crossed up'], ['cross_dn', 'Crossed down'],
  ['above_ma', 'RSI above MA'], ['below_ma', 'RSI below MA'],
] as const
const TREND_OPTIONS = [['all', 'All trends'], ['above', 'RSI above MA'], ['below', 'RSI below MA']] as const
const PER_PAGE_OPTIONS = [25, 50, 100]

function apiError(err: unknown): string {
  const e = err as { response?: { data?: { detail?: string } }; message?: string }
  return e?.response?.data?.detail || e?.message || 'Request failed'
}

type Sortable = { key: string; label: string; sortKey?: string; align?: 'left' | 'right' }

export function RsiCrossScreenerPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const marketOpen = useEquityMarketOpen()
  const [searchParams, setSearchParams] = useSearchParams()

  const source = searchParams.get('source') === 'futures' ? 'futures' : 'cash'
  const timeframe = source === 'cash' ? '1D' : (searchParams.get('timeframe') === '1W' ? '1W' : '1D')
  const q = searchParams.get('q') ?? ''
  const sector = searchParams.get('sector') ?? ''
  const signal = searchParams.get('signal') ?? 'all'
  const trend = searchParams.get('trend') ?? 'all'
  const rsiMin = searchParams.get('rsi_min') ?? ''
  const rsiMax = searchParams.get('rsi_max') ?? ''
  const sort = searchParams.get('sort') ?? 'symbol'
  const dir = searchParams.get('dir') === 'desc' ? 'desc' : 'asc'
  const page = Math.max(1, Number.parseInt(searchParams.get('page') ?? '1', 10) || 1)
  const perPageRaw = Number.parseInt(searchParams.get('per_page') ?? '25', 10)
  const perPage = PER_PAGE_OPTIONS.includes(perPageRaw) ? perPageRaw : 25

  const [qInput, setQInput] = useState(q)
  const [sectorInput, setSectorInput] = useState(sector)
  const [rsiMinInput, setRsiMinInput] = useState(rsiMin)
  const [rsiMaxInput, setRsiMaxInput] = useState(rsiMax)
  const [saveName, setSaveName] = useState('')
  const [selectedSaved, setSelectedSaved] = useState('')
  const [screenMsg, setScreenMsg] = useState<{ tone: 'ok' | 'err'; text: string } | null>(null)
  const [exporting, setExporting] = useState(false)

  useEffect(() => { setQInput(q) }, [q])
  useEffect(() => { setSectorInput(sector) }, [sector])
  useEffect(() => { setRsiMinInput(rsiMin) }, [rsiMin])
  useEffect(() => { setRsiMaxInput(rsiMax) }, [rsiMax])

  function updateParams(patch: Record<string, string | number | null | undefined>, resetPage = true) {
    const next = new URLSearchParams(searchParams)
    for (const [key, value] of Object.entries(patch)) {
      if (value == null || value === '' || value === 'all') next.delete(key)
      else next.set(key, String(value))
    }
    if (resetPage && !('page' in patch)) next.delete('page')
    setSearchParams(next, { replace: true })
  }

  function applyTextFilters(e?: FormEvent) {
    e?.preventDefault()
    updateParams({
      q: qInput.trim() || null,
      sector: sectorInput.trim().toUpperCase() || null,
      rsi_min: rsiMinInput.trim() || null,
      rsi_max: rsiMaxInput.trim() || null,
    })
  }

  function setSource(nextSource: 'cash' | 'futures') {
    if (nextSource === source) return
    updateParams({
      source: nextSource === 'futures' ? 'futures' : null,
      timeframe: null,
    })
  }

  function selectSort(key: string) {
    const nextDir = sort === key && dir === 'asc' ? 'desc' : 'asc'
    updateParams({
      sort: key === 'symbol' ? null : key,
      dir: nextDir === 'asc' ? null : nextDir,
    })
  }

  function clearAll() {
    setSearchParams(new URLSearchParams(), { replace: true })
    setScreenMsg(null)
  }

  function filterQueryString(): string {
    const p = new URLSearchParams(searchParams)
    p.delete('page')
    p.delete('per_page')
    return p.toString()
  }

  const requestParams: ScreenerParams = {
    source,
    timeframe,
    q: q || undefined,
    sector: sector || undefined,
    signal,
    trend,
    rsi_min: rsiMin || undefined,
    rsi_max: rsiMax || undefined,
    sort,
    dir,
    page,
    per_page: perPage,
  }

  const statusQ = useQuery({ queryKey: ['rsi-cross-status'], queryFn: fetchRsiCrossStatus, staleTime: 60_000 })
  const screensQ = useQuery({ queryKey: ['rsi-cross-screens'], queryFn: fetchRsiCrossScreens, staleTime: 30_000 })
  const screenerQ = useQuery({
    queryKey: ['rsi-cross-screener', requestParams, marketOpen],
    queryFn: () => fetchRsiCrossScreener(requestParams),
    staleTime: 15_000,
    retry: 1,
    placeholderData: previous => previous,
    refetchInterval: query => {
      const data = query.state.data
      if (source === 'cash' && marketOpen && data?.source === 'cash') {
        return (data.cash_meta?.refresh_seconds ?? 20) * 1000
      }
      return false
    },
  })
  const liveQuotesQ = useQuery({
    queryKey: ['rsi-cross-live-quotes', marketOpen],
    queryFn: fetchRsiCrossLiveQuotes,
    enabled: source === 'futures',
    staleTime: 10_000,
    retry: 1,
    refetchInterval: marketOpen ? 20_000 : false,
  })

  const saveMutation = useMutation({
    mutationFn: createRsiCrossScreen,
    onSuccess: created => {
      qc.invalidateQueries({ queryKey: ['rsi-cross-screens'] })
      setSaveName('')
      setScreenMsg({ tone: 'ok', text: `Screen “${created.name}” saved.` })
    },
    onError: err => setScreenMsg({ tone: 'err', text: apiError(err) }),
  })
  const deleteMutation = useMutation({
    mutationFn: deleteRsiCrossScreen,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['rsi-cross-screens'] })
      setSelectedSaved('')
      setScreenMsg({ tone: 'ok', text: 'Saved screen deleted.' })
    },
    onError: err => setScreenMsg({ tone: 'err', text: apiError(err) }),
  })

  function handleSave(e: FormEvent) {
    e.preventDefault()
    const name = saveName.trim()
    if (name.length < 2 || name.length > 80) {
      setScreenMsg({ tone: 'err', text: 'Screen name must be between 2 and 80 characters.' })
      return
    }
    saveMutation.mutate({ name, query_string: filterQueryString(), timeframe })
  }

  function applySavedScreen() {
    const chosen = (screensQ.data ?? []).find(s => String(s.id) === selectedSaved)
    if (!chosen) return
    navigate(`/rsi-cross/screener${chosen.query_string ? `?${chosen.query_string}` : ''}`)
    setScreenMsg({ tone: 'ok', text: `Applied “${chosen.name}”.` })
  }

  async function handleExport() {
    setExporting(true)
    setScreenMsg(null)
    try {
      const filename = await downloadRsiCrossCsv({
        source, timeframe, q: q || undefined, sector: sector || undefined, signal, trend,
        rsi_min: rsiMin || undefined, rsi_max: rsiMax || undefined, sort, dir,
      })
      setScreenMsg({ tone: 'ok', text: `Exported ${filename}` })
    } catch (err) {
      setScreenMsg({ tone: 'err', text: `Export failed: ${apiError(err)}` })
    } finally {
      setExporting(false)
    }
  }

  const status = statusQ.data ?? screenerQ.data?.info
  const suspects = suspectMap(status)
  const data = screenerQ.data
  const rows = data?.rows ?? []
  const effectiveSource = data?.source ?? source
  const effectiveTimeframe = data?.timeframe ?? timeframe
  const cashMeta = data?.cash_meta ?? null
  const liveQuotes: Record<string, LiveQuote> = liveQuotesQ.data?.quotes ?? {}
  const screens = screensQ.data ?? []

  const columns: Sortable[] = effectiveSource === 'futures'
    ? [
        { key: 'symbol', label: 'Symbol', sortKey: 'symbol' },
        { key: 'sector', label: 'Sector', sortKey: 'sector' },
        { key: 'close', label: 'Close (EOD)', sortKey: 'close' },
        { key: 'chg1d', label: 'Chg 1D', sortKey: 'change_1d_pct' },
        { key: 'chg5', label: effectiveTimeframe === '1W' ? 'Chg 5W' : 'Chg 5D', sortKey: 'change_5d_pct' },
        { key: 'cash_ltp', label: 'Cash LTP' },
        { key: 'volume', label: 'Volume', sortKey: 'volume' },
        { key: 'oi', label: 'OI · ΔOI%', sortKey: 'oi' },
        { key: 'rsi', label: 'RSI', sortKey: 'rsi' },
        { key: 'rsi_ma', label: 'RSI-MA', sortKey: 'rsi_ma' },
        { key: 'rsi_gap', label: 'RSI Gap', sortKey: 'rsi_gap' },
        { key: 'rsi_change', label: 'RSI Chg', sortKey: 'rsi_change' },
        { key: 'signal', label: 'Signal', sortKey: 'signal' },
        { key: 'pos_52w', label: '52W Range', sortKey: 'pos_52w' },
      ]
    : [
        { key: 'symbol', label: 'Symbol', sortKey: 'symbol' },
        { key: 'sector', label: 'Sector', sortKey: 'sector' },
        { key: 'close', label: 'LTP', sortKey: 'close' },
        { key: 'chg1d', label: 'Chg 1D', sortKey: 'change_1d_pct' },
        { key: 'chg5', label: 'Chg 5D', sortKey: 'change_5d_pct' },
        { key: 'volume', label: 'Volume', sortKey: 'volume' },
        { key: 'rsi', label: 'RSI', sortKey: 'rsi' },
        { key: 'rsi_ma', label: 'RSI-MA', sortKey: 'rsi_ma' },
        { key: 'rsi_gap', label: 'RSI Gap', sortKey: 'rsi_gap' },
        { key: 'rsi_change', label: 'RSI Chg', sortKey: 'rsi_change' },
        { key: 'signal', label: 'Signal', sortKey: 'signal' },
        { key: 'pos_52w', label: '52W Range', sortKey: 'pos_52w' },
      ]

  return (
    <div>
      <RsiCrossHeader />
      <WarningBanner status={status} />

      {/* Filters + actions */}
      <Card style={{ marginBottom: 10 }} bodyStyle={{ padding: '10px 12px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <div style={{ display: 'flex', gap: 3 }}>
            <button type="button" onClick={() => setSource('cash')} style={buttonStyle(source === 'cash', RC.green)}>Live cash</button>
            <button type="button" onClick={() => setSource('futures')} style={buttonStyle(source === 'futures', RC.blue)}>Futures EOD</button>
          </div>
          {source === 'futures' && (
            <div style={{ display: 'flex', gap: 3 }}>
              <button type="button" onClick={() => updateParams({ timeframe: null })} style={buttonStyle(timeframe === '1D', RC.green)}>1D</button>
              <button type="button" onClick={() => updateParams({ timeframe: '1W' })} style={buttonStyle(timeframe === '1W', RC.green)}>1W</button>
            </div>
          )}
          <form onSubmit={applyTextFilters} style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
            <input value={qInput} onChange={e => setQInput(e.target.value)} placeholder="Search symbol" aria-label="Search symbol"
              style={inputStyle({ width: 130 })} />
            <input value={sectorInput} onChange={e => setSectorInput(e.target.value.toUpperCase())} placeholder="Sector" aria-label="Sector"
              style={inputStyle({ width: 120 })} />
            <select value={signal} onChange={e => updateParams({ signal: e.target.value })} aria-label="Signal" style={inputStyle()}>
              {SIGNAL_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <select value={trend} onChange={e => updateParams({ trend: e.target.value })} aria-label="Trend" style={inputStyle()}>
              {TREND_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <input value={rsiMinInput} onChange={e => setRsiMinInput(e.target.value)} placeholder="RSI min" aria-label="RSI minimum"
              inputMode="decimal" style={inputStyle({ width: 68 })} />
            <input value={rsiMaxInput} onChange={e => setRsiMaxInput(e.target.value)} placeholder="RSI max" aria-label="RSI maximum"
              inputMode="decimal" style={inputStyle({ width: 68 })} />
            <button type="submit" style={buttonStyle(true, RC.green)}>Apply</button>
            <button type="button" onClick={clearAll} style={buttonStyle(false)}>Clear</button>
          </form>
          <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
            {screenerQ.isFetching && <span style={{ fontSize: 10, color: RC.dim }}>Refreshing…</span>}
            {data && <span style={{ fontSize: 11, color: RC.sub }}><b style={{ color: RC.text, fontFamily: 'monospace' }}>{data.total}</b> symbols</span>}
            <button type="button" onClick={handleExport} disabled={exporting} style={buttonStyle(false, RC.green, { color: RC.green, borderColor: RC.green + '77' })}>
              {exporting ? 'Exporting…' : 'Export CSV'}
            </button>
          </div>
        </div>

        {/* Saved screens bar */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', marginTop: 9, paddingTop: 9, borderTop: `1px solid ${RC.border}` }}>
          <span style={{ fontSize: 10, fontWeight: 700, color: RC.muted, letterSpacing: 0.8 }}>SAVED SCREENS</span>
          <select value={selectedSaved} onChange={e => setSelectedSaved(e.target.value)} aria-label="Saved screens" style={inputStyle({ maxWidth: 260 })}>
            <option value="">{screens.length ? `Select saved screen (${screens.length})` : 'No saved screens'}</option>
            {screens.map(s => (
              <option key={s.id} value={String(s.id)}>{s.name} — {savedSummary(s.query_string, s.timeframe)}</option>
            ))}
          </select>
          <button type="button" onClick={applySavedScreen} disabled={!selectedSaved} style={buttonStyle(false, RC.green, { opacity: selectedSaved ? 1 : 0.45 })}>Apply saved</button>
          <button type="button" onClick={() => { if (selectedSaved) deleteMutation.mutate(Number(selectedSaved)) }}
            disabled={!selectedSaved || deleteMutation.isPending}
            style={buttonStyle(false, RC.red, { color: RC.red, borderColor: RC.red + '55', opacity: selectedSaved ? 1 : 0.45 })}>
            {deleteMutation.isPending ? 'Deleting…' : 'Delete'}
          </button>
          <form onSubmit={handleSave} style={{ display: 'flex', alignItems: 'center', gap: 5, marginLeft: 'auto' }}>
            <input value={saveName} onChange={e => setSaveName(e.target.value)} placeholder="Save current screen as…" aria-label="Screen name"
              style={inputStyle({ width: 180 })} />
            <button type="submit" disabled={saveMutation.isPending} style={buttonStyle(true, RC.green)}>
              {saveMutation.isPending ? 'Saving…' : 'Save screen'}
            </button>
          </form>
        </div>
        {screenMsg && (
          <div style={{ marginTop: 7, fontSize: 11, color: screenMsg.tone === 'ok' ? RC.green : RC.red }}>{screenMsg.text}</div>
        )}
      </Card>

      {/* Cash metadata / fallback notices */}
      {data?.fallback_notice && (
        <div style={{ marginBottom: 10, padding: '7px 11px', borderRadius: 6, border: `1px solid ${RC.amber}55`, background: RC.amber + '0D', color: RC.amber, fontSize: 11 }}>
          {data.fallback_notice}
        </div>
      )}
      {effectiveSource === 'cash' && cashMeta && (
        <div style={{
          display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 10,
          padding: '6px 11px', borderRadius: 6, border: `1px solid ${RC.border}`, background: RC.panel,
          fontSize: 10, color: RC.sub,
        }}>
          <Pill label={cashMeta.status_text} color={cashMeta.market_open ? RC.green : RC.muted} />
          <span>Live NSE cash RSI · quote <span style={{ color: RC.text, fontFamily: 'monospace' }}>{cashMeta.quote_time_display || '—'}</span></span>
          <span>Fetched <span style={{ color: RC.text, fontFamily: 'monospace' }}>{cashMeta.fetched_time_ist}</span></span>
          <span><span style={{ color: RC.green }}>{cashMeta.live_symbols}</span>/{cashMeta.history_symbols} live</span>
          <span>EOD through <span style={{ color: RC.text, fontFamily: 'monospace' }}>{cashMeta.latest_date}</span></span>
          {cashMeta.stale_quotes && <span style={{ color: RC.amber }}>stale quotes (cached fallback)</span>}
          {!cashMeta.market_open && <span style={{ color: RC.dim }}>Market closed — refreshes during equity hours (09:00–15:45 IST)</span>}
          {cashMeta.warnings?.map((w, i) => <span key={i} style={{ color: RC.amber }}>{w}</span>)}
        </div>
      )}
      {effectiveSource === 'futures' && liveQuotesQ.isError && (
        <div style={{ marginBottom: 10, fontSize: 10, color: RC.amber }}>
          Live cash quotes unavailable — Cash LTP column will show —.
        </div>
      )}

      {screenerQ.isLoading && !data && <LoadingBox label="Loading screener…" />}
      {screenerQ.isError && !data && (
        <ErrorBox message={apiError(screenerQ.error)} onRetry={() => screenerQ.refetch()} />
      )}

      {data && (
        <Card bodyStyle={{ padding: 0 }}>
          {rows.length === 0 ? (
            <div style={{ padding: 26, textAlign: 'center', color: RC.muted, fontSize: 12 }}>
              No symbols match these filters. <button type="button" onClick={clearAll} style={{ background: 'none', border: 'none', color: RC.green, cursor: 'pointer', fontSize: 12 }}>Clear filters</button>
            </div>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
                <thead>
                  <tr style={{ borderBottom: `1px solid ${RC.border}`, background: RC.panel }}>
                    {columns.map(col => {
                      const active = col.sortKey === sort
                      return (
                        <th key={col.key} style={{ textAlign: 'left', padding: '7px 8px', whiteSpace: 'nowrap' }}>
                          {col.sortKey ? (
                            <button type="button" onClick={() => selectSort(col.sortKey!)} style={tableHeaderButtonStyle(active)}>
                              {col.label}{active ? (dir === 'asc' ? ' ▲' : ' ▼') : ''}
                            </button>
                          ) : (
                            <span style={{ fontSize: 10, fontWeight: 800, letterSpacing: 0.6, textTransform: 'uppercase', color: RC.muted }}>{col.label}</span>
                          )}
                        </th>
                      )
                    })}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row: RsiRow) => {
                    const drops = suspects.get(row.symbol)
                    const live = liveQuotes[row.symbol]
                    return (
                      <tr
                        key={row.symbol}
                        onClick={() => navigate(`/rsi-cross/symbol/${encodeURIComponent(row.slug)}`)}
                        style={{ borderBottom: `1px solid ${RC.border}55`, cursor: 'pointer' }}
                        onMouseEnter={e => (e.currentTarget.style.background = RC.hover)}
                        onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
                      >
                        <td style={{ padding: '6px 8px', whiteSpace: 'nowrap' }}>
                          <Link
                            to={`/rsi-cross/symbol/${encodeURIComponent(row.slug)}`}
                            onClick={e => e.stopPropagation()}
                            style={{ color: RC.text, fontWeight: 800, fontFamily: 'monospace', textDecoration: 'none' }}
                          >{row.symbol}</Link>
                          {drops?.length ? <span title={suspectTitle(drops)} style={{ color: RC.amber, marginLeft: 5 }}>⚠</span> : null}
                        </td>
                        <td style={{ padding: '6px 8px', color: RC.muted, whiteSpace: 'nowrap' }}>{row.sector || '—'}</td>
                        <td style={{ padding: '6px 8px', fontFamily: 'monospace', color: RC.text }}>{fmtNum(row.close)}</td>
                        <td style={{ padding: '6px 8px', fontFamily: 'monospace', color: changeColor(row.change_1d_pct) }}>{fmtPct(row.change_1d_pct)}</td>
                        <td style={{ padding: '6px 8px', fontFamily: 'monospace', color: changeColor(row.change_5d_pct) }}>{fmtPct(row.change_5d_pct)}</td>
                        {effectiveSource === 'futures' && (
                          <td style={{ padding: '6px 8px', fontFamily: 'monospace', whiteSpace: 'nowrap' }}>
                            {live ? (
                              <>
                                <span style={{ color: RC.text }}>{live.ltp}</span>
                                <span style={{ marginLeft: 4, color: live.direction === 'up' ? RC.green : live.direction === 'down' ? RC.red : RC.muted }}>{live.change_pct}</span>
                                {live.stale && <span title="Stale quote" style={{ color: RC.amber, marginLeft: 3 }}>~</span>}
                              </>
                            ) : <span style={{ color: RC.dim }}>—</span>}
                          </td>
                        )}
                        <td style={{ padding: '6px 8px', fontFamily: 'monospace', color: RC.sub, whiteSpace: 'nowrap' }}>
                          {fmtVol(row.volume)}
                          {row.volume_change_pct != null && (
                            <span
                              title={`vs previous ${effectiveTimeframe === '1W' ? 'week' : 'day'}: ${fmtPct(row.volume_change_pct, 1)}`}
                              style={{ marginLeft: 4, color: row.volume_change_pct >= 0 ? RC.green : RC.red, fontSize: 9 }}
                            >{row.volume_change_pct >= 0 ? '▲' : '▼'}</span>
                          )}
                        </td>
                        {effectiveSource === 'futures' && (
                          <td style={{ padding: '6px 8px', fontFamily: 'monospace', whiteSpace: 'nowrap' }}>
                            <span style={{ color: RC.text }}>{fmtVol(row.oi)}</span>
                            {row.oi_roll ? (
                              <span title="Contract rolled — ΔOI% suppressed" style={{ marginLeft: 5, color: RC.amber, fontSize: 10 }}>roll</span>
                            ) : row.oi_change_pct != null ? (
                              <span style={{ marginLeft: 5, color: changeColor(row.oi_change_pct) }}>{fmtPct(row.oi_change_pct, 1)}</span>
                            ) : null}
                          </td>
                        )}
                        <td style={{ padding: '6px 8px', fontFamily: 'monospace', color: row.rsi != null && row.rsi > 70 ? RC.amber : row.rsi != null && row.rsi < 30 ? RC.blue : RC.text }}>{fmtNum(row.rsi)}</td>
                        <td style={{ padding: '6px 8px', fontFamily: 'monospace', color: RC.muted }}>{fmtNum(row.rsi_ma)}</td>
                        <td style={{ padding: '6px 8px', fontFamily: 'monospace', color: changeColor(row.rsi_gap) }}>{row.rsi_gap != null ? `${row.rsi_gap >= 0 ? '+' : ''}${row.rsi_gap.toFixed(2)}` : '—'}</td>
                        <td style={{ padding: '6px 8px', fontFamily: 'monospace', color: changeColor(row.rsi_change) }}>{row.rsi_change != null ? `${row.rsi_change >= 0 ? '+' : ''}${row.rsi_change.toFixed(2)}` : '—'}</td>
                        <td style={{ padding: '6px 8px', whiteSpace: 'nowrap' }}>
                          <Pill label={row.signal} color={signalColor(row.signal_key)} />
                          {row.bars_since_cross != null && <span style={{ marginLeft: 5, fontSize: 10, color: RC.dim }}>{ageText(row.bars_since_cross)}</span>}
                        </td>
                        <td style={{ padding: '6px 8px', fontFamily: 'monospace', color: RC.sub, whiteSpace: 'nowrap' }}
                          title={row.high_52w != null && row.low_52w != null ? `52W range: ${fmtNum(row.low_52w)} – ${fmtNum(row.high_52w)}` : ''}>
                          {row.pos_52w != null ? `${Math.round(row.pos_52w)}%` : '—'}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}

          {/* Pagination */}
          <div style={{
            display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap',
            padding: '8px 12px', borderTop: `1px solid ${RC.border}`, fontSize: 10, color: RC.muted,
          }}>
            <span>
              Showing {data.total === 0 ? 0 : (data.page - 1) * data.per_page + 1}–{Math.min(data.total, data.page * data.per_page)} of {data.total}
              {' · '}page {data.page} / {data.pages}
            </span>
            <span style={{ color: RC.dim }}>{effectiveSource === 'futures' ? `Futures EOD · ${effectiveTimeframe}` : 'Live NSE cash · 1D'}</span>
            <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 5 }}>
              <select
                value={perPage}
                onChange={e => updateParams({ per_page: Number(e.target.value) === 25 ? null : e.target.value })}
                aria-label="Rows per page" style={inputStyle({ padding: '3px 6px', fontSize: 10 })}
              >
                {PER_PAGE_OPTIONS.map(n => <option key={n} value={n}>{n} / page</option>)}
              </select>
              <button type="button" disabled={data.page <= 1} onClick={() => updateParams({ page: data.page - 1 > 1 ? data.page - 1 : null }, false)}
                style={buttonStyle(false, RC.green, { opacity: data.page <= 1 ? 0.4 : 1 })}>Prev</button>
              <button type="button" disabled={data.page >= data.pages} onClick={() => updateParams({ page: data.page + 1 }, false)}
                style={buttonStyle(false, RC.green, { opacity: data.page >= data.pages ? 0.4 : 1 })}>Next</button>
            </div>
          </div>
        </Card>
      )}
    </div>
  )
}

export default RsiCrossScreenerPage
