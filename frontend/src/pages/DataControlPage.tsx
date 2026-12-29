import { Fragment, useState, useRef, useEffect, useCallback, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, fetchDataStatus, getApiErrorDetail, streamSse, type SseMessage } from '../api/client'
import { fetchRsiCrossStatus } from '../api/rsiCross'
import './DataControlPage.css'

async function killBackend(): Promise<void> {
  try { await api.post('/data/kill') } catch {}
}

type ModuleInfo = {
  label: string
  status: 'OK' | 'EMPTY' | 'PARTIAL' | 'UNKNOWN'
  records: string
  coverage?: string
  last_modified?: string | null
  as_of_date?: string | null
}

function StatusBadge({ status, label }: { status: string; label?: string }) {
  const colors: Record<string, string> = {
    OK:      '#22C55E',
    EMPTY:   '#EF4444',
    PARTIAL: '#F59E0B',
    RUNNING: '#F59E0B',
    UNKNOWN: '#64748B',
  }
  const c = colors[status] ?? '#64748B'
  return (
    <span style={{
      backgroundColor: c + '14', color: c,
      border: `1px solid ${c}55`,
      padding: '1px 6px', borderRadius: 4,
      fontSize: 8.5, fontWeight: 800, whiteSpace: 'nowrap',
    }}>
      {label ?? status}
    </span>
  )
}

// ── Daily Pipeline Panel ──────────────────────────────────────────────────────

type StageInfo = {
  label:        string
  status:       string   // RUNNING | DONE | FAILED | TIMEOUT | STOPPED | PENDING | UNKNOWN
  section?:     string   // populated by /pipeline/status from STAGE_SECTIONS
  order?:       number   // display order from the backend stage registry
  started_at?:  string
  finished_at?: string
  duration_s?:  number
  elapsed_s?:   number
  estimate_s?:  number
  eta_s?:       number
  progress_pct?: number
  progress_basis?: string
  process_alive?: boolean
  last_output?: string
  timeout_s?:   number
  error?:       string
}

type PipelineStatus = {
  state:         string  // IDLE | RUNNING | DONE | FAILED | STOPPED
  run_id:        string | null
  started_at:    string | null
  last_run_at:   string | null
  current_stage: string | null
  current_label: string | null
  next_run_ist:  string | null
  active_pid?:   number | null
  heartbeat_at?: string | null
  stages:        Record<string, StageInfo>
}

// Stage labels, sections and display order come from /api/pipeline/status
// (the backend merges the full current STAGES registry with the saved run
// snapshot), so newly added stages appear without a frontend release. Only
// the few stage IDs with an exact data-status counterpart are mapped here;
// unmatched stages show an em dash instead of a misleading proxy dataset.
const STAGE_STATUS_KEY: Record<string, string> = {
  '1A_bhavcopy_equity':          'bhavcopy_equity',
  '1B_bhavcopy_fno':             'bhavcopy_fno',
  '1C_corp_actions':             'corporate_actions',
  '1D_equity_master':            'equity_master',
  '1E_price_adjust':             'adjusted_equity',
  '1F_stock_history':            'stock_history_cache',
  '1G_rsi_cross':                'rsi_cross',
  '5A_participant_acquisition':  'participant_flows',
  '6A_sector_capital_flow':      'sector_flow_scores',
  '7A_block_bulk_deals':         'block_bulk_deals',
  '8A_price_momentum':           'price_momentum',
  '8B_bull_run_probability':     'bull_run_probability',
  '12_ml_scorer':                'ml_scores_combined',
  'C1_trade_conviction':         'trade_conviction_scores',
  'A1_technical_indicators':     'technical_indicators',
  'A2_fno_intelligence':         'fno_intelligence',
}

// Map backfill engine keys to labels/descriptions
const BACKFILL_ENGINES: { key: string; label: string; desc: string }[] = [
  { key: 'results_acquisition',               label: 'Financial Results (recent)',       desc: 'Last 7 integrated quarters NSE XBRL P&L' },
  { key: 'results_acquisition_full',          label: 'Financial Results (full backfill)', desc: 'Full FY2018+ XBRL history' },
  { key: 'valuation_15b',                     label: 'Valuation Scores',                 desc: 'P/E, ROE per symbol' },
  { key: 'extended_financials_15b',           label: 'Extended Financials (recent)',     desc: 'OPM, ROCE, Book Value, Sales CAGR' },
  { key: 'extended_financials_15b_backfill',  label: 'Extended Financials (backfill)',   desc: '3Y growth window history' },
  { key: 'shp_acquisition',                   label: 'Shareholding (recent)',            desc: 'FII/DII/promoter % for last 8 quarters from NSE' },
  { key: 'shp_acquisition_full',              label: 'Shareholding (full backfill)',     desc: 'Full FY2008+ quarterly history' },
  { key: 'stock_history_full',                label: 'Stock History Cache (full rebuild)', desc: 'Rebuild all per-symbol parquet from scratch' },
]

const ENGINE_TO_STATUS: Record<string, string> = {
  results_acquisition:              'quarterly_results',
  results_acquisition_full:         'quarterly_results',
  valuation_15b:                    'valuation_scores',
  extended_financials_15b:          'extended_financials',
  extended_financials_15b_backfill: 'extended_financials',
  shp_acquisition:                  'shareholding',
  shp_acquisition_full:             'shareholding',
  stock_history_full:               'stock_history_cache',
}

function stageColor(status: string): string {
  if (status === 'DONE')    return '#22C55E'
  if (status === 'RUNNING') return '#F59E0B'
  if (status === 'FAILED' || status === 'TIMEOUT') return '#EF4444'
  return '#334155'
}

function stateColor(state: string): string {
  if (state === 'RUNNING') return '#F59E0B'
  if (state === 'DONE')    return '#22C55E'
  if (state === 'FAILED')  return '#EF4444'
  if (state === 'STOPPED') return '#64748B'
  return '#334155'
}

function formatEta(seconds?: number): string {
  if (seconds == null || !Number.isFinite(seconds)) return '--'
  if (seconds < 60) return `${Math.max(0, Math.round(seconds))}s`
  const minutes = Math.floor(seconds / 60)
  const remainder = Math.round(seconds % 60)
  return `${minutes}m ${remainder}s`
}

function fmtClock(seconds?: number | null): string {
  if (seconds == null || !Number.isFinite(seconds)) return '--:--'
  const total = Math.max(0, Math.round(seconds))
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

function ProgressBar({
  pct, color = '#F59E0B', height = 5, gradient,
}: { pct: number; color?: string; height?: number; gradient?: [string, string] }) {
  const safePct = Math.max(0, Math.min(100, Number.isFinite(pct) ? pct : 0))
  return (
    <div style={{ height, minWidth: 76, backgroundColor: '#1E2332', borderRadius: 3, overflow: 'hidden' }}>
      <div style={{
        width: `${safePct}%`, height, borderRadius: 3,
        background: gradient ? `linear-gradient(90deg, ${gradient[0]}, ${gradient[1]})` : color,
        transition: 'width 0.5s',
      }} />
    </div>
  )
}

// ── Side drawer (verbose logs live here; table rows stay compact) ─────────────

function SideDrawer({
  testId, title, subtitle, badge, badgeColor = '#F59E0B', onClose, onStop, headerExtra, footer, children,
}: {
  testId: string
  title: string
  subtitle?: string
  badge?: string
  badgeColor?: string
  onClose: () => void
  onStop?: () => void
  headerExtra?: ReactNode
  footer?: ReactNode
  children: ReactNode
}) {
  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 80, display: 'flex', justifyContent: 'flex-end' }}>
      <div onClick={onClose} style={{ position: 'absolute', inset: 0, background: 'rgba(2,6,23,0.6)' }} />
      <aside data-testid={testId} className="dc-drawer" style={{
        position: 'relative', height: '100%',
        background: '#0C111A', borderLeft: '1px solid #1E2332',
        boxShadow: '-18px 0 40px rgba(0,0,0,0.5)',
        display: 'flex', flexDirection: 'column',
      }}>
        <div style={{ padding: '10px 12px', borderBottom: '1px solid #1E2332', display: 'flex', alignItems: 'flex-start', gap: 8 }}>
          <div style={{ minWidth: 0, flex: 1 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span style={{ color: '#F8FAFC', fontWeight: 800, fontSize: 11.5 }}>{title}</span>
              {badge && (
                <span style={{
                  fontSize: 8.5, fontWeight: 800, padding: '1px 6px', borderRadius: 4,
                  border: `1px solid ${badgeColor}55`, color: badgeColor, background: `${badgeColor}14`,
                }}>{badge}</span>
              )}
            </div>
            {subtitle && <div style={{ color: '#64748B', fontSize: 9, marginTop: 2 }}>{subtitle}</div>}
          </div>
          {onStop && <button onClick={onStop} className="dc-btn red xs">Stop</button>}
          <button onClick={onClose} className="dc-close-x">Close</button>
        </div>
        {headerExtra && <div style={{ padding: '8px 12px', borderBottom: '1px solid #182030' }}>{headerExtra}</div>}
        <div style={{ flex: 1, minHeight: 0, padding: '8px 12px', display: 'flex', flexDirection: 'column' }}>
          {children}
        </div>
        {footer && (
          <div style={{ padding: '6px 12px', borderTop: '1px solid #1E2332', color: '#64748B', fontSize: 9 }}>
            {footer}
          </div>
        )}
      </aside>
    </div>
  )
}

// ── Daily Pipeline Panel ──────────────────────────────────────────────────────

function DailyPipelinePanel({
  allStatus,
}: {
  allStatus: Record<string, ModuleInfo>
}) {
  const [ps, setPs]               = useState<PipelineStatus | null>(null)
  const [log, setLog]             = useState<Record<string, unknown>[]>([])
  const [showLog, setShowLog]     = useState(false)
  const [actionMsg, setActionMsg] = useState('')
  const [runRequested, setRunRequested] = useState(false)
  const requestedBaselineRef = useRef<string | null>(null)
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const fetchStatus = useCallback(async () => {
    try {
      const r = await api.get('/pipeline/status', {
        headers: { 'Cache-Control': 'no-cache', Pragma: 'no-cache' },
      })
      setPs(r.data)
    } catch {}
  }, [])

  const fetchLog = useCallback(async () => {
    try {
      const r = await api.get('/pipeline/log', { params: { n: 60 } })
      setLog(r.data)
    } catch {}
  }, [])

  useEffect(() => {
    fetchStatus()
    const tick = () => {
      fetchStatus()
      if (showLog) fetchLog()
    }
    pollRef.current = setInterval(
      tick,
      runRequested || ps?.state === 'RUNNING' ? (showLog ? 2000 : 5000) : 30000,
    )
    return () => { if (pollRef.current) clearInterval(pollRef.current) }
  }, [ps?.state, runRequested, showLog, fetchStatus, fetchLog])

  useEffect(() => {
    if (!runRequested || !ps?.run_id) return
    const newRun = ps.run_id !== requestedBaselineRef.current
    if (newRun && ps.state !== 'RUNNING') setRunRequested(false)
  }, [runRequested, ps?.run_id, ps?.state])

  async function runNow() {
    setActionMsg('')
    try {
      await api.post('/pipeline/run')
      requestedBaselineRef.current = ps?.run_id ?? null
      setRunRequested(true)
      setActionMsg('Pipeline started.')
      fetchStatus()
    } catch (err) {
      const status = (err as { response?: { status?: number } } | null)?.response?.status
      setActionMsg(status ? getApiErrorDetail(err, 'Already running.') : 'Could not reach backend.')
    }
  }

  async function killPipeline() {
    setActionMsg('')
    try {
      const r = await api.post('/pipeline/stop')
      setActionMsg(r.data?.message ?? 'Stop signal sent.')
      fetchStatus()
    } catch { setActionMsg('Could not reach backend.') }
  }

  const isRunning  = runRequested || ps?.state === 'RUNNING'
  // /pipeline/status returns every registered stage with section/order/label
  // metadata (current registry merged with the saved run snapshot).
  const stageEntries = Object.entries(ps?.stages ?? {})
    .map(([id, stage]) => ({ id, ...stage }))
    .sort((a, b) => (a.order ?? Number.MAX_SAFE_INTEGER) - (b.order ?? Number.MAX_SAFE_INTEGER))
  const stageSections: { title: string; stages: Array<{ id: string } & StageInfo> }[] = []
  for (const entry of stageEntries) {
    const title = entry.section || 'Pipeline Stages'
    let section = stageSections.find(s => s.title === title)
    if (!section) {
      section = { title, stages: [] }
      stageSections.push(section)
    }
    section.stages.push(entry)
  }
  const doneCount = stageEntries.filter(s => s.status === 'DONE').length
  const failedCount = stageEntries.filter(s => s.status === 'FAILED' || s.status === 'TIMEOUT').length
  const curState = ps?.state ?? 'IDLE'

  function stageTip(entry: { id: string } & StageInfo, isCurr: boolean): string {
    const parts = [`${entry.label || entry.id}: ${isCurr ? 'RUNNING' : (entry.status ?? 'PENDING')}`]
    if (entry.progress_pct != null) parts.push(`${Math.round(entry.progress_pct)}%`)
    if (entry.eta_s != null) parts.push(`ETA ${formatEta(entry.eta_s)}`)
    if (entry.process_alive != null && (isCurr || entry.status === 'RUNNING')) {
      parts.push(entry.process_alive ? 'process alive' : 'process not found')
    }
    if (entry.error) parts.push(entry.error)
    return parts.join(' · ')
  }

  return (
    <section className="dc-card" data-testid="daily-pipeline">
      {/* Header row */}
      <div className="dc-card-head">
        <h2 className="dc-card-title">DAILY PIPELINE</h2>
        <span style={{
          fontSize: 8.5, fontWeight: 800, letterSpacing: 0.6,
          color: stateColor(curState),
          border: `1px solid ${stateColor(curState)}55`,
          background: `${stateColor(curState)}14`,
          padding: '1px 7px', borderRadius: 4,
        }}>
          {curState}
        </span>
        <span className="dc-hint">
          Mon-Fri 18:00 IST · next {ps?.next_run_ist ?? '--'} · last run {ps?.last_run_at ?? 'never'}
        </span>
        {isRunning && ps?.current_label && (
          <span className="dc-hint" style={{ color: '#F59E0B' }}>· Running: {ps.current_label}</span>
        )}
        {isRunning && (
          <span className="dc-hint" style={{ color: ps?.active_pid ? '#4ADE80' : '#F59E0B' }}>
            · {ps?.active_pid ? `PID ${ps.active_pid}` : 'starting'}
          </span>
        )}
        <span className="dc-spacer" />
        {actionMsg && <span className="dc-hint" style={{ color: '#94A3B8' }}>{actionMsg}</span>}
        {isRunning && (
          <button onClick={killPipeline} className="dc-btn red">KILL</button>
        )}
        <button
          onClick={runNow} disabled={isRunning}
          className="dc-btn green"
        >
          {isRunning ? 'Running...' : 'Run Now'}
        </button>
      </div>

      {/* Progress strip — all stages coloured by section */}
      <div style={{ marginBottom: 6 }}>
        <div style={{ display: 'flex', gap: 2 }} data-testid="pipeline-stage-strip">
          {stageEntries.map(entry => {
            const isCurr = isRunning && ps?.current_stage === entry.id
            const col = stageColor(isCurr ? 'RUNNING' : entry.status)
            return (
              <div key={entry.id} title={stageTip(entry, isCurr)}
                data-testid={`pipeline-segment-${entry.id}`}
                style={{
                  flex: 1, height: 8, borderRadius: 2,
                  backgroundColor: col,
                  opacity: entry.status === 'PENDING' || entry.status === 'UNKNOWN' ? 0.45 : 1,
                  transition: 'background-color 0.4s',
                }}
              />
            )
          })}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 4, flexWrap: 'wrap' }}>
          <span data-testid="pipeline-stages-complete" style={{ fontSize: 9, color: '#94A3B8' }}>
            {doneCount}/{stageEntries.length} stages complete
          </span>
          <span className="dc-hint" style={{ fontSize: 9 }}>
            hover a stage segment for progress, ETA and process state
          </span>
          {failedCount > 0 && (
            <span style={{ fontSize: 9, color: '#F87171' }}>· {failedCount} failed/timeout</span>
          )}
        </div>
      </div>

      {/* Sectioned stage tables */}
      <div className="dc-table-wrap">
        <table className="dc-table" style={{ minWidth: 760 }}>
          <thead>
            <tr>
              <th style={{ width: '30%' }}>STAGE</th>
              <th style={{ width: '10%' }}>STATUS</th>
              <th style={{ width: '18%' }}>RECORDS</th>
              <th style={{ width: '21%' }}>COVERAGE</th>
              <th className="num" style={{ width: '8%', textAlign: 'right' }}>DURATION</th>
              <th style={{ width: '13%' }}>FINISHED</th>
            </tr>
          </thead>
          <tbody>
            {stageSections.map(section => {
              const sectionDone = section.stages.filter(s => s.status === 'DONE').length
              return (
                <Fragment key={section.title}>
                  <tr className="dc-section-row">
                    <td colSpan={6}>{section.title} — {sectionDone}/{section.stages.length}</td>
                  </tr>
                  {section.stages.map(entry => {
                    const id     = entry.id
                    const s      = entry
                    const isCurr = isRunning && ps?.current_stage === id
                    const colRaw = isCurr ? '#F59E0B' : stageColor(s.status)
                    const pillColor = colRaw === '#334155' ? '#64748B' : colRaw
                    const dataKey = STAGE_STATUS_KEY[id]
                    const dataInfo = dataKey ? allStatus[dataKey] : undefined
                    return (
                      <tr key={id} title={stageTip(entry, isCurr)}>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          <span style={{ color: isCurr ? '#F59E0B' : '#CBD5E1', fontWeight: isCurr ? 700 : 500 }}>
                            {isCurr ? '> ' : ''}{s.label || id}
                          </span>
                          {s.error ? (
                            <span style={{ color: '#F87171', marginLeft: 6, fontSize: 8.5 }}>
                              — {s.error.slice(0, 50)}
                            </span>
                          ) : null}
                        </td>
                        <td>
                          <span style={{
                            color: pillColor, border: `1px solid ${pillColor}55`,
                            background: `${pillColor}14`,
                            padding: '1px 6px', borderRadius: 4,
                            fontSize: 8.5, fontWeight: 800, whiteSpace: 'nowrap',
                          }}>
                            {isCurr ? 'RUNNING' : (s.status ?? 'PENDING')}
                          </span>
                        </td>
                        <td className="num" style={{ color: '#94A3B8', fontSize: 9 }}>
                          {dataInfo?.records ?? '--'}
                        </td>
                        <td style={{ color: '#64748B', fontSize: 9 }}>
                          {dataInfo?.coverage ?? dataInfo?.as_of_date ?? '--'}
                        </td>
                        <td className="num r" style={{ color: '#94A3B8' }}>
                          {s?.duration_s != null ? `${s.duration_s}s` : '--'}
                        </td>
                        <td className="num" style={{ color: '#64748B', fontSize: 9 }}>
                          {s?.finished_at ?? '--'}
                        </td>
                      </tr>
                    )
                  })}
                </Fragment>
              )
            })}
          </tbody>
        </table>
      </div>

      {/* Log toggle */}
      <div style={{ marginTop: 6, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <button
          onClick={() => { setShowLog(v => !v); if (!showLog) fetchLog() }}
          className="dc-btn xs"
        >
          {showLog ? 'Hide Log' : 'Show Log'}
        </button>
        <span className="dc-hint" style={{ fontSize: 9 }}>
          Last 60 stage entries from refresh_log.csv · live heartbeat includes progress, ETA and process state
        </span>
      </div>

      {showLog && (
        <div style={{
          marginTop: 8, backgroundColor: '#0A0D14',
          border: '1px solid #1E2332', borderRadius: 5,
          padding: 8, maxHeight: 220, overflowY: 'auto',
          fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 10, color: '#94A3B8',
        }}>
          <div style={{
            display: 'grid',
            gridTemplateColumns: '1fr 60px 90px 55px 50px 60px 100px',
            gap: '0 8px', color: '#475569', marginBottom: 4, fontWeight: 700,
          }}>
            <span>Stage</span><span>Status</span><span>Progress</span><span>ETA</span><span>Alive</span><span>Elapsed</span><span>Finished</span>
          </div>
          {isRunning && ps?.current_stage && ps.stages[ps.current_stage] && (() => {
            const live = ps.stages[ps.current_stage]
            const liveColor = live.process_alive ? '#F59E0B' : '#EF4444'
            return (
              <div style={{
                display: 'grid', gridTemplateColumns: '1fr 60px 90px 55px 50px 60px 100px',
                gap: '0 8px', borderBottom: '1px solid #F59E0B55', padding: '5px 0',
              }}>
                <span style={{ color: '#F59E0B', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  LIVE: {live.label ?? ps.current_stage}
                </span>
                <span style={{ color: liveColor }}>{live.process_alive ? 'RUNNING' : 'CHECKING'}</span>
                <span style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                  <ProgressBar pct={live.progress_pct ?? 0} />
                  <span style={{ color: '#F59E0B' }}>{Math.round(live.progress_pct ?? 0)}%</span>
                </span>
                <span style={{ color: '#F59E0B' }}>{formatEta(live.eta_s)}</span>
                <span style={{ color: liveColor }}>{live.process_alive ? 'YES' : 'NO'}</span>
                <span style={{ color: '#64748B' }}>{live.elapsed_s != null ? `${live.elapsed_s}s` : '--'}</span>
                <span style={{ color: '#64748B' }}>--</span>
              </div>
            )
          })()}
          {log.slice().reverse().map((row, i) => {
            const st  = String(row.status ?? '')
            const col = st === 'DONE' ? '#22C55E' : st === 'FAILED' || st === 'TIMEOUT' ? '#EF4444' : '#64748B'
            return (
              <div key={i} style={{
                display: 'grid', gridTemplateColumns: '1fr 60px 90px 55px 50px 60px 100px',
                gap: '0 8px', borderBottom: '1px solid #1E233220', padding: '2px 0',
              }}>
                <span style={{ color: '#94A3B8' }}>{String(row.label ?? row.stage_id ?? '')}</span>
                <span style={{ color: col }}>{st}</span>
                <span style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                  <ProgressBar pct={st === 'DONE' ? 100 : 0} color={col} />
                  <span style={{ color: col }}>{st === 'DONE' ? '100%' : '--'}</span>
                </span>
                <span style={{ color: '#64748B' }}>--</span>
                <span style={{ color: '#64748B' }}>--</span>
                <span style={{ color: '#64748B' }}>{String(row.duration_s ?? '--')}</span>
                <span style={{ color: '#64748B' }}>{String(row.finished_at ?? '--').slice(0, 19)}</span>
              </div>
            )
          })}
        </div>
      )}
    </section>
  )
}

// ── Backfill Historical Data Panel ────────────────────────────────────────────

type BatchProgress = {
  label: string
  pct: number
  done: boolean
  n?: number | null
  total?: number | null
}

function batchLabelFromLine(line: unknown): string {
  const text = String(line ?? '')
  const match = text.match(/^(.*?):\s+\d+%\|/)
  return match?.[1]?.trim() || 'Batch'
}

type OverallProgress = {
  engine: string
  state: 'running' | 'done' | 'failed' | 'stopped' | 'interrupted'
  pct: number
  sub_pct?: number | null
  phase?: string | null
  phase_index?: number | null
  phases_total?: number | null
  done?: number | null
  total?: number | null
  label?: string | null
  unit?: string | null
  detail?: string | null
  elapsed_s?: number
  elapsed?: string | null
  eta_s?: number | null
  eta?: string | null
  eta_clock?: string | null
  duration?: string | null
}

type BackfillRunSummary = {
  engine: string
  run_id?: number | null
  status: string
  started_at?: string | null
  finished_at?: string | null
  started_at_iso?: string | null
  finished_at_iso?: string | null
  duration_s?: number | null
  duration?: string | null
  pct?: number | null
  phase?: string | null
  detail?: string | null
  done?: number | null
  total?: number | null
  unit?: string | null
  source?: 'run' | 'artifact' | string
  artifact?: string | null
  progress?: OverallProgress | null
}

type BackfillRunHistory = {
  last_run?: BackfillRunSummary | null
  last_success?: BackfillRunSummary | null
  history?: BackfillRunSummary[]
}

type BackfillRunsResponse = {
  runs?: Record<string, BackfillRunHistory>
  generated_at?: string
}

// Coverage strings from /data/status can be very long (e.g. 24 quarter labels).
// Keep backfill rows dense: show a compact range and keep the full text in title.
function compactCoverage(value?: string | null): { text: string; full: string } {
  const full = value ?? ''
  if (!full) return { text: '--', full: '' }
  if (full.length <= 36) return { text: full, full }
  const parts = full.split(',').map(p => p.trim()).filter(Boolean)
  if (parts.length > 2) return { text: `${parts[0]} … ${parts[parts.length - 1]} (${parts.length})`, full }
  return { text: `${full.slice(0, 33)}…`, full }
}

function phaseLabel(prog: OverallProgress): string {
  const idx = prog.phase_index ?? null
  const tot = prog.phases_total ?? null
  const prefix = idx && tot ? `Phase ${idx}/${tot}` : ''
  if (prefix && prog.phase) return `${prefix}: ${prog.phase}`
  return prefix || prog.phase || ''
}

function runStatusLabel(status: string): string {
  if (status === 'done') return 'Completed'
  if (status === 'failed') return 'Failed'
  if (status === 'stopped') return 'Stopped'
  if (status === 'interrupted') return 'Interrupted'
  return status.charAt(0).toUpperCase() + status.slice(1)
}

function progressHeadline(prog: OverallProgress): string {
  const total = prog.total ?? 0
  const done = prog.done ?? 0
  const unit = prog.unit ?? ''
  if (total > 0) {
    if (unit === 'window' || unit === 'quarter' || unit === 'batch') {
      const current = Math.min(total, done < total ? done + 1 : total)
      const word = unit.charAt(0).toUpperCase() + unit.slice(1)
      return `${word} ${current} / ${total}${prog.label ? ` · ${prog.label}` : ''}`
    }
    const word = unit === 'symbol' ? 'symbols' : unit === 'file' ? 'files' : (unit || 'steps')
    const showLabel = prog.label && !prog.label.includes(String(total))
    return `${done} / ${total} ${word}${showLabel ? ` · ${prog.label}` : ''}`
  }
  return phaseLabel(prog) || 'Running'
}

function BackfillProgressCell({
  engineKey, prog, dataInfo, history,
}: {
  engineKey: string
  prog?: OverallProgress
  dataInfo?: ModuleInfo
  history?: BackfillRunHistory
}) {
  const coverage = compactCoverage(dataInfo?.coverage ?? dataInfo?.as_of_date)
  const idleSub = dataInfo
    ? `${dataInfo.records}${coverage.text !== '--' ? ` · ${coverage.text}` : ''}`
    : 'No data record available'

  // Running: live aggregate progress from backend overall_progress events
  if (prog && prog.state === 'running') {
    const pct = Math.max(0, Math.min(100, Number.isFinite(prog.pct) ? prog.pct : 0))
    const subParts: string[] = []
    const ph = phaseLabel(prog)
    if (ph) subParts.push(ph)
    subParts.push(`${prog.elapsed ?? fmtClock(prog.elapsed_s ?? 0)} elapsed`)
    if (prog.eta_clock) subParts.push(`est. completion ${prog.eta_clock}`)
    if (prog.detail) subParts.push(prog.detail)
    return (
      <div data-testid={`backfill-progress-${engineKey}`} data-state="running">
        <div className="dc-prog-line">
          <span style={{ color: '#CBD5E1', fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {progressHeadline(prog)}
          </span>
          <span style={{ display: 'inline-flex', gap: 8, flexShrink: 0 }}>
            <b>{Math.round(pct)}%</b>
            <span>{prog.eta ? `ETA ${prog.eta}` : 'ETA estimating'}</span>
          </span>
        </div>
        <div className="dc-prog-track">
          <i style={{ width: `${pct}%`, background: 'linear-gradient(90deg,#D97706,#FBBF24)' }} />
        </div>
        {prog.sub_pct != null && (
          <div
            data-testid={`backfill-sub-progress-${engineKey}`}
            className="dc-prog-track dc-prog-track-sub"
            title={`Current batch: ${Math.round(prog.sub_pct)}%`}
          >
            <i style={{ width: `${Math.max(0, Math.min(100, prog.sub_pct))}%`, background: 'linear-gradient(90deg,#1D4ED8,#60A5FA)' }} />
          </div>
        )}
        <div className="dc-prog-sub" title={subParts.join(' · ')}>{subParts.join(' · ')}</div>
      </div>
    )
  }

  // Finished in this session (done / failed / stopped)
  if (prog && (prog.state === 'done' || prog.state === 'failed' || prog.state === 'stopped')) {
    const pct = prog.state === 'done' ? 100 : Math.max(0, Math.min(100, prog.pct || 0))
    const col = prog.state === 'done' ? '#22C55E' : prog.state === 'failed' ? '#EF4444' : '#64748B'
    const grad: [string, string] = prog.state === 'done' ? ['#15803D', '#22C55E']
      : prog.state === 'failed' ? ['#B91C1C', '#EF4444'] : ['#334155', '#64748B']
    const headline = prog.state === 'done' ? 'Completed' : prog.state === 'failed' ? 'Failed' : 'Stopped'
    const took = prog.duration ?? fmtClock(prog.elapsed_s ?? 0)
    const sub = prog.state === 'done' && dataInfo
      ? `${dataInfo.records}${coverage.text !== '--' ? ` · ${coverage.text}` : ''}`
      : [phaseLabel(prog), prog.detail].filter(Boolean).join(' · ') || `${took} elapsed`
    return (
      <div data-testid={`backfill-progress-${engineKey}`} data-state={prog.state}>
        <div className="dc-prog-line">
          <span style={{ color: '#CBD5E1', fontWeight: 600 }}>{headline}</span>
          <span style={{ display: 'inline-flex', gap: 8, flexShrink: 0 }}>
            <b style={{ color: col }}>{Math.round(pct)}%</b>
            <span>took {took}</span>
          </span>
        </div>
        <div className="dc-prog-track">
          <i style={{ width: `${pct}%`, background: `linear-gradient(90deg, ${grad[0]}, ${grad[1]})` }} />
        </div>
        <div className="dc-prog-sub" title={sub}>{sub}</div>
      </div>
    )
  }

  const lastSuccess = history?.last_success ?? null
  const lastAttempt = history?.last_run ?? null
  const attemptAfterSuccess = Boolean(
    lastAttempt && lastSuccess
      && lastAttempt.status !== 'done'
      && (!lastSuccess.finished_at_iso || !lastAttempt.finished_at_iso
        || lastAttempt.finished_at_iso >= lastSuccess.finished_at_iso),
  )

  // Persisted last successful run (or artifact last update) — survives sessions/restarts.
  if (lastSuccess) {
    const recorded = lastSuccess.source !== 'artifact'
    const when = lastSuccess.finished_at || lastSuccess.started_at || 'time unavailable'
    const took = lastSuccess.duration
      ?? (lastSuccess.duration_s != null ? fmtClock(lastSuccess.duration_s) : null)
    const headline = `Last successful run · ${when}`
    const metrics = dataInfo
      ? `${dataInfo.records}${coverage.text !== '--' ? ` · ${coverage.text}` : ''}`
      : (lastSuccess.detail ? `${lastSuccess.detail}` : 'Recorded run completed')
    const subParts = [metrics]
    if (recorded && lastSuccess.done != null && lastSuccess.total != null) {
      subParts.push(`${lastSuccess.done}/${lastSuccess.total} ${lastSuccess.unit ?? 'steps'}`)
    }
    if (!recorded) subParts.push('file artifact')
    const title = [
      headline,
      lastSuccess.started_at ? `started ${lastSuccess.started_at}` : null,
      lastSuccess.duration ? `took ${lastSuccess.duration}` : null,
      attemptAfterSuccess && lastAttempt
        ? `latest attempt ${runStatusLabel(lastAttempt.status)} ${lastAttempt.finished_at || lastAttempt.started_at || ''}`.trim()
        : null,
    ].filter(Boolean).join(' · ')
    return (
      <div data-testid={`backfill-progress-${engineKey}`} data-state="last-success" title={title}>
        <div className="dc-prog-line">
          <span style={{ color: '#CBD5E1', fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {headline}
          </span>
          <span style={{ display: 'inline-flex', gap: 8, flexShrink: 0 }}>
            <b style={{ color: '#4ADE80' }}>100%</b>
            <span>{took ? `took ${took}` : recorded ? 'completed' : 'present'}</span>
          </span>
        </div>
        <div className="dc-prog-track">
          <i style={{ width: '100%', background: 'linear-gradient(90deg, #15803D, #22C55E)' }} />
        </div>
        <div className="dc-prog-sub" title={subParts.join(' · ')}>{subParts.join(' · ')}</div>
        {attemptAfterSuccess && lastAttempt && (
          <div
            data-testid={`backfill-last-attempt-${engineKey}`}
            style={{ fontSize: 8.5, color: '#F59E0B', marginTop: 2 }}
          >
            Latest attempt {runStatusLabel(lastAttempt.status).toLowerCase()} · {lastAttempt.finished_at || lastAttempt.started_at || 'time unavailable'}
          </div>
        )}
      </div>
    )
  }

  // Attempts recorded but no successful run yet.
  if (lastAttempt) {
    const when = lastAttempt.finished_at || lastAttempt.started_at || 'time unavailable'
    const failed = lastAttempt.status === 'failed'
    const col = failed ? '#EF4444' : '#F59E0B'
    const pct = lastAttempt.status === 'done' ? 100 : Math.max(0, Math.min(100, lastAttempt.pct ?? 0))
    return (
      <div
        data-testid={`backfill-progress-${engineKey}`}
        data-state={lastAttempt.status}
        title={`Last attempt ${runStatusLabel(lastAttempt.status)} · ${when}`}
      >
        <div className="dc-prog-line">
          <span style={{ color: '#CBD5E1', fontWeight: 600 }}>Last run {runStatusLabel(lastAttempt.status).toLowerCase()} · {when}</span>
          <span style={{ display: 'inline-flex', gap: 8, flexShrink: 0 }}>
            <b style={{ color: col }}>{Math.round(pct)}%</b>
            <span>no success</span>
          </span>
        </div>
        <div className="dc-prog-track">
          <i style={{ width: `${pct}%`, background: col }} />
        </div>
        <div className="dc-prog-sub">No successful run recorded{dataInfo ? ` · ${idleSub}` : ''}</div>
      </div>
    )
  }

  // Fallback to dataset metadata for engines without recorded history.
  const ok = dataInfo?.status === 'OK'
  const col = ok ? '#15803D' : dataInfo?.status === 'PARTIAL' ? '#D97706' : '#334155'
  const lastModified = dataInfo?.last_modified
  const headline = dataInfo
    ? lastModified
      ? `Last data update · ${lastModified}`
      : (ok ? 'Data present' : `Data ${dataInfo.status.toLowerCase()}`)
    : 'Never run · no data record'
  const right = ok ? '100%' : '0%'
  const tail = ok ? 'ready' : dataInfo ? 'run to refresh' : 'no data record'
  return (
    <div data-testid={`backfill-progress-${engineKey}`} data-state="idle">
      <div className="dc-prog-line">
        <span style={{ color: lastModified ? '#CBD5E1' : '#94A3B8', fontWeight: lastModified ? 600 : undefined }}>{headline}</span>
        <span style={{ display: 'inline-flex', gap: 8, flexShrink: 0 }}>
          <b style={{ color: ok ? '#4ADE80' : '#64748B' }}>{right}</b>
          <span>{tail}</span>
        </span>
      </div>
      <div className="dc-prog-track">
        <i style={{ width: ok ? '100%' : '0%', background: `linear-gradient(90deg, ${col}, ${ok ? '#22C55E' : '#64748B'})` }} />
      </div>
      <div className="dc-prog-sub" title={coverage.full ? `${dataInfo?.records ?? ''} · ${coverage.full}` : idleSub}>{idleSub}</div>
    </div>
  )
}

function BackfillPanel({
  allStatus,
  runHistory,
  onRunComplete,
}: {
  allStatus: Record<string, ModuleInfo>
  runHistory: Record<string, BackfillRunHistory>
  onRunComplete: () => void
}) {
  const [running, setRunning]       = useState<string | null>(null)
  const [logs, setLogs]             = useState<Record<string, string[]>>({})
  const [progress, setProgress]     = useState<Record<string, OverallProgress>>({})
  const [batches, setBatches]       = useState<Record<string, BatchProgress[]>>({})
  const [drawerEngine, setDrawerEngine] = useState<string | null>(null)
  const logRef = useRef<HTMLDivElement>(null)
  const activeAbort = useRef<AbortController | null>(null)
  const streamSeq = useRef(0)

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight
  }, [logs, drawerEngine])

  function streamEngine(key: string, onEvent: (data: SseMessage) => void, onDone: (allDone: boolean) => void) {
    activeAbort.current?.abort()
    const seq = ++streamSeq.current
    const controller = new AbortController()
    activeAbort.current = controller
    let finished = false
    let allDone = false
    const finish = () => {
      if (finished || seq !== streamSeq.current) return
      finished = true
      if (activeAbort.current === controller) activeAbort.current = null
      onDone(allDone)
    }
    streamSse(`/data/run/${key}`, (data) => {
      if (data.ping) return
      if (data.all_done) allDone = true
      onEvent(data)
    }, controller.signal).then(finish).catch(finish)
  }

  function openEngineStream(key: string, reset: boolean) {
    setRunning(key)
    setDrawerEngine(key)
    if (reset) {
      setLogs(prev => ({ ...prev, [key]: [`Starting ${key}...`] }))
      setBatches(prev => ({ ...prev, [key]: [] }))
      setProgress(prev => ({
        ...prev,
        [key]: {
          engine: key, state: 'running', pct: 0, phase: 'Starting',
          elapsed_s: 0, elapsed: '00:00', eta: null, eta_clock: null,
        },
      }))
    } else {
      // Page refresh / reconnect: keep replayed log + batch history.
      setProgress(prev => prev[key] ? prev : ({
        ...prev,
        [key]: {
          engine: key, state: 'running', pct: 0, phase: 'Reattaching to running engine',
          elapsed_s: 0, elapsed: '00:00', eta: null, eta_clock: null,
        },
      }))
    }
    let terminal = false
    streamEngine(key, (data) => {
      if (data.type === 'overall_progress') {
        const evt = data as unknown as OverallProgress
        if (evt.state === 'done' || evt.state === 'failed' || evt.state === 'stopped') terminal = true
        setProgress(prev => ({ ...prev, [key]: { ...(prev[key] ?? { engine: key }), ...evt, engine: key } }))
        return
      }
      if (data.type === 'progress') {
        const label = String(data.label ?? batchLabelFromLine(data.line))
        const pct = Math.max(0, Math.min(100, Number(data.pct) || 0))
        const n = data.n != null ? Number(data.n) : null
        const total = data.total != null ? Number(data.total) : null
        setBatches(prev => {
          const list = prev[key] ?? []
          const next = list.slice()
          const last = next[next.length - 1]
          const item: BatchProgress = { label, pct, done: pct >= 100, n, total }
          if (!last) {
            next.push(item)
          } else if (!last.done && last.label === label && pct >= last.pct) {
            next[next.length - 1] = item
          } else if (last.label === label && last.done && pct >= 100) {
            next[next.length - 1] = item
          } else {
            next.push(item)
          }
          return { ...prev, [key]: next }
        })
        return
      }
      if (data.line !== undefined) {
        setLogs(prev => ({ ...prev, [key]: [...(prev[key] ?? []), String(data.line)] }))
      }
    }, (allDone) => {
      if (!terminal) {
        setProgress(prev => {
          const cur = prev[key]
          if (!cur || cur.state !== 'running') return prev
          const nextState: OverallProgress['state'] = allDone ? 'done' : 'stopped'
          return {
            ...prev,
            [key]: {
              ...cur,
              state: nextState,
              pct: nextState === 'done' ? 100 : cur.pct,
              eta: null,
              eta_clock: null,
              duration: nextState === 'done' ? (cur.elapsed ?? fmtClock(cur.elapsed_s ?? 0)) : cur.duration,
            },
          }
        })
      }
      setRunning(null)
      onRunComplete()
    })
  }

  function runEngine(key: string) {
    openEngineStream(key, true)
  }

  // After a page refresh, reattach to whatever engine is still running on the backend.
  useEffect(() => {
    let disposed = false
    api.get<{ running?: boolean; engine?: string | null }>('/data/running', { timeout: 10000 })
      .then(res => {
        if (disposed) return
        const active = String(res.data?.engine ?? '')
        if (res.data?.running && active) openEngineStream(active, false)
      })
      .catch(() => { /* no active run or backend offline */ })
    return () => { disposed = true }
  }, [])

  function stopAll() {
    const key = running
    streamSeq.current++
    activeAbort.current?.abort()
    activeAbort.current = null
    killBackend()
    setRunning(null)
    if (key) {
      setProgress(prev => {
        const cur = prev[key]
        if (!cur || cur.state !== 'running') return prev
        return { ...prev, [key]: { ...cur, state: 'stopped', eta: null, eta_clock: null } }
      })
      setLogs(prev => ({ ...prev, [key]: [...(prev[key] ?? []), 'Stopped by user.'] }))
    }
  }

  const busy = running !== null
  const drawerMeta = drawerEngine ? BACKFILL_ENGINES.find(e => e.key === drawerEngine) : undefined
  const drawerProg = drawerEngine ? progress[drawerEngine] : undefined
  const drawerLines = drawerEngine ? (logs[drawerEngine] ?? []) : []
  const drawerBatches = drawerEngine ? (batches[drawerEngine] ?? []) : []

  return (
    <section className="dc-card" data-testid="backfill-panel">
      <div className="dc-card-head">
        <h2 className="dc-card-title">BACKFILL HISTORICAL DATA</h2>
        <span className="dc-hint">
          Manual runs only — not part of daily schedule · verbose logs open in a side drawer, rows stay compact
        </span>
        <span className="dc-spacer" />
        <span className="dc-hint">Progress + ETA · last successful run retained</span>
        {busy && <button onClick={stopAll} className="dc-btn red xs">STOP</button>}
      </div>

      <div className="dc-table-wrap">
        <table className="dc-table" style={{ minWidth: 1060, tableLayout: 'fixed' }}>
          <thead>
            <tr>
              <th style={{ width: '18%' }}>ENGINE</th>
              <th style={{ width: '16%' }}>DESCRIPTION</th>
              <th style={{ width: '7%' }}>STATUS</th>
              <th style={{ width: '9%' }}>RECORDS</th>
              <th style={{ width: '12%' }}>COVERAGE</th>
              <th style={{ width: '29%' }}>OVERALL PROGRESS / ETA</th>
              <th style={{ width: '9%', textAlign: 'center' }}>ACTION</th>
            </tr>
          </thead>
          <tbody>
            {BACKFILL_ENGINES.map(({ key, label, desc }) => {
              const dataKey  = ENGINE_TO_STATUS[key]
              const dataInfo = dataKey ? allStatus[dataKey] : undefined
              const prog     = progress[key]
              const history  = runHistory[key]
              const rowActive = running === key
              const hasLogs  = (logs[key] ?? []).length > 0
              const statusFor = rowActive
                ? 'RUNNING'
                : prog?.state === 'failed'
                  ? 'FAILED'
                  : prog?.state === 'stopped'
                    ? 'STOPPED'
                    : dataInfo?.status
                      ?? (history?.last_success ? 'OK' : history?.last_run?.status === 'failed' ? 'FAILED' : undefined)
              const cov = compactCoverage(dataInfo?.coverage ?? dataInfo?.as_of_date)
              return (
                <tr key={key} data-testid={`backfill-row-${key}`} className={rowActive ? 'dc-row-running' : undefined}>
                  <td>
                    <div style={{ color: rowActive ? '#F59E0B' : '#E2E8F0', fontWeight: 700, lineHeight: 1.3 }}>{label}</div>
                    <div style={{ color: '#64748B', fontSize: 8.5, marginTop: 1, whiteSpace: 'nowrap' }}>{key}</div>
                  </td>
                  <td title={desc} style={{ color: '#64748B', fontSize: 9.5, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{desc}</td>
                  <td className="c">
                    {statusFor === 'RUNNING'
                      ? <StatusBadge status="RUNNING" />
                      : statusFor === 'FAILED'
                        ? <StatusBadge status="EMPTY" label="FAILED" />
                        : statusFor === 'STOPPED'
                          ? <StatusBadge status="UNKNOWN" label="STOPPED" />
                          : dataInfo
                            ? <StatusBadge status={dataInfo.status} />
                            : history?.last_success
                              ? <StatusBadge status="OK" label="LAST OK" />
                              : <span style={{ color: '#475569' }}>--</span>}
                  </td>
                  <td className="num" title={dataInfo?.records} style={{ color: '#94A3B8', fontSize: 9, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{dataInfo?.records ?? '--'}</td>
                  <td title={cov.full} style={{ color: '#64748B', fontSize: 9, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{cov.text}</td>
                  <td>
                    <BackfillProgressCell engineKey={key} prog={prog} dataInfo={dataInfo} history={history} />
                  </td>
                  <td className="c">
                    <div style={{ display: 'flex', gap: 4, justifyContent: 'center' }}>
                      {rowActive ? (
                        <>
                          <button data-testid={`backfill-log-${key}`} onClick={() => setDrawerEngine(key)} className="dc-btn xs">Log</button>
                          <button data-testid={`backfill-stop-${key}`} onClick={stopAll} className="dc-btn red xs">Stop</button>
                        </>
                      ) : (
                        <>
                          <button
                            data-testid={`backfill-run-${key}`}
                            onClick={() => runEngine(key)}
                            disabled={busy}
                            className="dc-btn green xs"
                          >
                            Run
                          </button>
                          {hasLogs && (
                            <button data-testid={`backfill-log-${key}`} onClick={() => setDrawerEngine(key)} className="dc-btn xs">Log</button>
                          )}
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {drawerEngine && (
        <SideDrawer
          testId="backfill-log-drawer"
          title={drawerMeta?.label ?? drawerEngine}
          subtitle={`${drawerEngine} · ${drawerMeta?.desc ?? ''}`}
          badge={drawerProg?.state ? drawerProg.state.toUpperCase() : (running === drawerEngine ? 'RUNNING' : undefined)}
          badgeColor={
            drawerProg?.state === 'done' ? '#22C55E'
              : drawerProg?.state === 'failed' ? '#EF4444'
                : drawerProg?.state === 'stopped' ? '#64748B' : '#F59E0B'
          }
          onClose={() => setDrawerEngine(null)}
          onStop={running === drawerEngine ? stopAll : undefined}
          headerExtra={drawerProg ? (
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 9.5, color: '#94A3B8', marginBottom: 4 }}>
                <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {drawerProg.state === 'running' ? progressHeadline(drawerProg) : phaseLabel(drawerProg) || progressHeadline(drawerProg)}
                </span>
                <b style={{ color: drawerProg.state === 'done' ? '#4ADE80' : '#F59E0B' }}>{Math.round(drawerProg.pct ?? 0)}%</b>
                {drawerProg.state === 'running' && <span>ETA {drawerProg.eta ?? 'estimating'}</span>}
                {drawerProg.state === 'done' && <span>took {drawerProg.duration ?? fmtClock(drawerProg.elapsed_s ?? 0)}</span>}
              </div>
              <ProgressBar
                pct={drawerProg.state === 'done' ? 100 : drawerProg.pct ?? 0}
                height={7}
                gradient={drawerProg.state === 'done' ? ['#15803D', '#22C55E'] : ['#D97706', '#FBBF24']}
              />
              <div style={{ fontSize: 8.5, color: '#64748B', marginTop: 4 }}>
                {[phaseLabel(drawerProg), `${drawerProg.elapsed ?? fmtClock(drawerProg.elapsed_s ?? 0)} elapsed`,
                  drawerProg.eta_clock ? `est. completion ${drawerProg.eta_clock}` : null,
                  drawerProg.detail].filter(Boolean).join(' · ')}
              </div>
            </div>
          ) : undefined}
          footer={`${drawerLines.length} log lines · ${drawerBatches.length} batch${drawerBatches.length === 1 ? '' : 'es'} · batch history stays in the log window`}
        >
          <div ref={logRef} className="dc-log" data-testid="backfill-log-lines">
            {drawerLines.map((line, i) => (
              <div key={i} style={{
                color: line.startsWith('ERROR') ? '#F87171'
                     : line.startsWith('---')   ? '#4ADE80'
                     : line.startsWith('Stopped') ? '#F59E0B'
                     : '#94A3B8',
              }}>
                {line || ' '}
              </div>
            ))}
            {running === drawerEngine && <div style={{ color: '#F59E0B' }}>... running ...</div>}
            {drawerBatches.length > 0 && (
              <div
                data-testid="backfill-sub-progress"
                style={{
                  marginTop: 10, paddingTop: 8,
                  borderTop: '1px solid #1E2332',
                  display: 'grid', gap: 7,
                }}
              >
                <div style={{ fontSize: 9, color: '#94A3B8' }}>
                  Sub-progress · batches ({drawerBatches.length})
                </div>
                {drawerBatches.map((batch, idx) => {
                  const isLast = idx === drawerBatches.length - 1
                  const active = isLast && !batch.done
                  const color = batch.done ? '#22C55E' : active ? '#60A5FA' : '#F59E0B'
                  const gradient: [string, string] = batch.done
                    ? ['#15803D', '#22C55E']
                    : active ? ['#1D4ED8', '#60A5FA'] : ['#78350F', '#F59E0B']
                  return (
                    <div key={`${batch.label}-${idx}`} data-testid={`backfill-batch-${idx}`}>
                      <div style={{
                        display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8,
                        fontSize: 9, color: '#94A3B8', marginBottom: 3,
                      }}>
                        <span style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {batch.label}
                          {batch.total ? ` · ${batch.n ?? 0}/${batch.total}` : ''}
                        </span>
                        <b style={{ color, flexShrink: 0 }}>
                          {Math.round(batch.pct)}%{batch.done ? ' ✓' : ''}
                        </b>
                      </div>
                      <ProgressBar pct={batch.pct} height={5} gradient={gradient} />
                    </div>
                  )
                })}
              </div>
            )}
            {drawerBatches.length === 0 && drawerProg?.state === 'running' && drawerProg.sub_pct != null && (
              <div
                data-testid="backfill-sub-progress"
                style={{
                  marginTop: 10, paddingTop: 8,
                  borderTop: '1px solid #1E2332',
                }}
              >
                <div style={{
                  display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                  fontSize: 9, color: '#94A3B8', marginBottom: 4,
                }}>
                  <span>Sub-progress · current batch</span>
                  <b style={{ color: '#60A5FA' }}>{Math.round(drawerProg.sub_pct)}%</b>
                </div>
                <ProgressBar
                  pct={drawerProg.sub_pct}
                  height={6}
                  gradient={['#1D4ED8', '#60A5FA']}
                />
              </div>
            )}
          </div>
        </SideDrawer>
      )}
    </section>
  )
}

// ── Backup Panel (Phase R1-D1) ────────────────────────────────────────────────

type BackupStatus = {
  target:          string
  drive_available: boolean
  last_run:        string | null
  last_result:     'VERIFIED' | 'FAILED' | 'NEVER_RUN'
  verified_dirs:   string[]
  schedule:        string
}

function BackupPanel() {
  const [status,    setStatus]    = useState<BackupStatus | null>(null)
  const [statusErr, setStatusErr] = useState('')
  const [running,   setRunning]   = useState(false)
  const [log,       setLog]       = useState<string[]>([])
  const [showLog,   setShowLog]   = useState(false)
  const logRef = useRef<HTMLDivElement>(null)
  const abortRef = useRef<AbortController | null>(null)
  const streamSeq = useRef(0)

  const loadStatus = async () => {
    try {
      const r = await api.get('/data/backup/status')
      setStatus(r.data); setStatusErr('')
    } catch (err) {
      const status = (err as { response?: { status?: number } } | null)?.response?.status
      // 404 = backend running an older build without this endpoint
      if (status) {
        setStatusErr(status === 404
          ? 'Backup status endpoint not found - restart the backend (stop.ps1 / start.ps1) to load it'
          : `Status request failed (HTTP ${status})`)
      } else {
        setStatusErr('Backend unreachable')
      }
    }
  }
  useEffect(() => { loadStatus() }, [])

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight
  }, [log, showLog])

  const runBackup = () => {
    abortRef.current?.abort()
    const seq = ++streamSeq.current
    const controller = new AbortController()
    abortRef.current = controller
    let finished = false
    const finish = () => {
      if (finished || seq !== streamSeq.current) return
      finished = true
      if (abortRef.current === controller) abortRef.current = null
      setRunning(false)
      loadStatus()
    }
    setRunning(true)
    setLog(['Starting backup pipeline...'])
    setShowLog(true)
    streamSse('/data/run/pipeline_backup', (data) => {
      if (data.ping) return
      if (data.line !== undefined) {
        setLog(prev => [...prev, String(data.line)])
      }
      if (data.all_done) finish()
    }, controller.signal).then(finish).catch(finish)
  }

  const stopBackup = () => {
    streamSeq.current++
    abortRef.current?.abort()
    abortRef.current = null
    killBackend()
    setRunning(false)
  }

  const resultColor =
    status?.last_result === 'VERIFIED' ? '#22C55E'
    : status?.last_result === 'FAILED' ? '#EF4444'
    : '#64748B'

  return (
    <section className="dc-card" data-testid="backup-panel">
      <div className="dc-card-head">
        <h2 className="dc-card-title">DATA BACKUP</h2>
        <span className="dc-hint">
          Mirrors raw data to external drive — also runs {status?.schedule?.toLowerCase() ?? 'weekly'}
        </span>
        <span className="dc-spacer" />
        {running && (
          <button onClick={stopBackup} className="dc-btn red xs">STOP</button>
        )}
        <button
          onClick={runBackup}
          disabled={running || !status?.drive_available}
          title={
            status === null ? (statusErr || 'Waiting for backup status...')
            : !status.drive_available ? 'Plug in the external drive first'
            : 'Mirror + verify raw data now'
          }
          className="dc-btn green"
        >
          {running ? 'Backing up...' : 'Run Backup Now'}
        </button>
        {log.length > 0 && !running && (
          <button onClick={() => setShowLog(v => !v)} className="dc-btn">
            {showLog ? 'Hide Log' : 'Log'}
          </button>
        )}
      </div>

      {/* Status endpoint unavailable — distinct from drive-not-found */}
      {statusErr && (
        <div className="dc-warn" style={{ whiteSpace: 'normal', marginBottom: 8, marginTop: 0 }}>
          {statusErr}
        </div>
      )}

      <div style={{ display: 'flex', alignItems: 'center', gap: 16, flexWrap: 'wrap', fontSize: 10 }}>
        {/* Drive status — three states: unknown / connected / not found */}
        <div>
          <span style={{ color: '#64748B' }}>Target: </span>
          <span data-testid="backup-target" style={{ color: '#94A3B8' }}>{status?.target ?? '—'}</span>
          {status === null ? (
            <span style={{
              marginLeft: 8, fontSize: 8.5, fontWeight: 800, padding: '1px 7px', borderRadius: 4,
              color: '#64748B', border: '1px solid #64748B55', background: '#64748B15',
            }}>STATUS UNKNOWN</span>
          ) : (
            <span style={{
              marginLeft: 8, fontSize: 8.5, fontWeight: 800, padding: '1px 7px', borderRadius: 4,
              color:      status.drive_available ? '#22C55E' : '#EF4444',
              border:     `1px solid ${status.drive_available ? '#22C55E' : '#EF4444'}55`,
              background: (status.drive_available ? '#22C55E' : '#EF4444') + '15',
            }}>
              {status.drive_available ? 'DRIVE CONNECTED' : 'DRIVE NOT FOUND'}
            </span>
          )}
        </div>

        {/* Last run */}
        <div>
          <span style={{ color: '#64748B' }}>Last backup: </span>
          <span style={{ color: resultColor, fontWeight: 700 }}>
            {status?.last_result === 'NEVER_RUN' ? 'never run' : `${status?.last_result}`}
          </span>
          {status?.last_run && <span style={{ color: '#64748B' }}> · {status.last_run}</span>}
        </div>

        {/* Verified dirs from last run */}
        {(status?.verified_dirs?.length ?? 0) > 0 && (
          <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
            {status!.verified_dirs.map((d, i) => (
              <span key={i} style={{
                fontSize: 8.5, padding: '1px 7px', borderRadius: 4,
                color: d.includes('MISMATCH') ? '#EF4444' : '#64748B',
                border: '1px solid #1E2332', background: '#0A0D14',
              }}>{d}</span>
            ))}
          </div>
        )}
      </div>

      {/* Live stream log in side drawer (same pattern as backfill) */}
      {showLog && (log.length > 0 || running) && (
        <SideDrawer
          testId="backup-log-drawer"
          title="Data Backup"
          subtitle="pipeline_backup · raw data mirror + verification"
          badge={running ? 'RUNNING' : 'LOG'}
          badgeColor={running ? '#F59E0B' : '#64748B'}
          onClose={() => setShowLog(false)}
          onStop={running ? stopBackup : undefined}
          footer={`${log.length} log lines`}
        >
          <div ref={logRef} className="dc-log" data-testid="backup-log-lines">
            {log.map((line, i) => (
              <div key={i} style={{
                color: line.includes('ERROR') || line.includes('FAIL') || line.includes('MISMATCH') ? '#F87171'
                     : line.includes('VERIFIED') || line.includes('COMPLETE') ? '#4ADE80'
                     : line.startsWith('---') ? '#60A5FA'
                     : '#94A3B8',
              }}>{line || ' '}</div>
            ))}
            {running && <div style={{ color: '#F59E0B' }}>... running ...</div>}
          </div>
        </SideDrawer>
      )}
    </section>
  )
}

// ── Main Page ─────────────────────────────────────────────────────────────────

export function DataControlPage() {
  const { data: status, isLoading, isFetching, refetch } = useQuery({
    queryKey: ['data_status'],
    queryFn:  fetchDataStatus,
    staleTime: 0,
    refetchOnWindowFocus: false,
  })
  const { data: runsData, refetch: refetchRuns } = useQuery({
    queryKey: ['data_backfill_runs'],
    queryFn:  () => api.get<BackfillRunsResponse>('/data/runs', { timeout: 10000 }).then(r => r.data),
    staleTime: 0,
    refetchOnWindowFocus: false,
  })
  const { data: rsiStatus } = useQuery({
    queryKey: ['data_control_rsi_cross_status'],
    queryFn:  fetchRsiCrossStatus,
    refetchInterval: 60000,
    retry: false,
  })

  if (isLoading) return (
    <div style={{ color: '#64748B', padding: 40, textAlign: 'center' }}>Scanning data modules...</div>
  )

  const acquisition  = (status?.acquisition  ?? {}) as Record<string, ModuleInfo>
  const intelligence = (status?.intelligence ?? {}) as Record<string, ModuleInfo>
  const allStatus    = { ...acquisition, ...intelligence }

  const acqOk  = Object.values(acquisition).filter(m => m.status === 'OK').length
  const intOk  = Object.values(intelligence).filter(m => m.status === 'OK').length
  const acqLen = Object.keys(acquisition).length
  const intLen = Object.keys(intelligence).length
  const total    = acqLen + intLen
  const totalOk  = acqOk + intOk
  const pct      = total > 0 ? Math.round((totalOk / total) * 100) : 0
  const notOk    = Object.values(allStatus).filter(m => m.status !== 'OK').length
  const healthColor = pct === 100 ? '#22C55E' : pct > 70 ? '#F59E0B' : '#EF4444'
  const healthGrad: [string, string] = pct === 100 ? ['#15803D', '#22C55E'] : pct > 70 ? ['#D97706', '#FBBF24'] : ['#B91C1C', '#EF4444']
  const rsiDrops = rsiStatus?.suspect_drops ?? []
  const rsiHealthy = !!rsiStatus && (rsiStatus.errors?.length ?? 0) === 0

  return (
    <div className="dc-page" data-testid="data-control-page">
      {/* Topbar */}
      <div className="dc-topbar">
        <div>
          <h1 className="dc-title">DATA CONTROL</h1>
          <div className="dc-sub">Platform health · data quality · daily pipeline · historical backfill</div>
        </div>
        <span className="dc-spacer" />
        <button
          onClick={() => refetch()}
          disabled={isFetching}
          className="dc-btn"
          style={{ color: isFetching ? '#22C55E' : '#94A3B8' }}
        >
          {isFetching ? 'Refreshing...' : 'Refresh Status'}
        </button>
      </div>

      {/* Health + RSI quality side-by-side */}
      <div className="dc-grid2">
        <section className="dc-card" data-testid="platform-health">
          <div className="dc-card-head">
            <h2 className="dc-card-title">PLATFORM HEALTH</h2>
            <span className="dc-hint">{totalOk}/{total} modules operational</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 14, flex: 1 }}>
            <div data-testid="health-pct" style={{ fontSize: 28, fontWeight: 800, color: healthColor, lineHeight: 1, fontVariantNumeric: 'tabular-nums' }}>
              {pct}%
            </div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div className="dc-bar" style={{ marginTop: 0, height: 8 }}>
                <i style={{ width: `${pct}%`, background: `linear-gradient(90deg, ${healthGrad[0]}, ${healthGrad[1]})` }} />
              </div>
              <div style={{ display: 'flex', gap: 12, marginTop: 6, fontSize: 9, color: '#64748B', flexWrap: 'wrap' }}>
                <span>Acquisition {acqOk}/{acqLen}</span>
                <span>Intelligence {intOk}/{intLen}</span>
                {notOk > 0 && <span style={{ color: '#F59E0B', marginLeft: 'auto' }}>{notOk} not OK</span>}
              </div>
            </div>
          </div>
        </section>

        {/* RSI Cross derived data quality (Phase 3 visibility) */}
        <section className="dc-card" data-testid="rsi-quality">
          <div className="dc-card-head">
            <h2 className="dc-card-title">RSI CROSS DATA QUALITY</h2>
            {rsiStatus && (
              <span style={{
                fontSize: 8.5, fontWeight: 800, padding: '1px 7px', borderRadius: 4,
                border: `1px solid ${rsiHealthy ? '#166534' : '#5B4218'}`,
                color: rsiHealthy ? '#4ADE80' : '#F59E0B',
                background: rsiHealthy ? 'rgba(34,197,94,.08)' : 'rgba(245,158,11,.08)',
              }}>{rsiHealthy ? 'STORE OK' : 'CHECK WARNINGS'}</span>
            )}
            <span className="dc-hint">
              built {rsiStatus?.mode ?? '—'} · {rsiStatus?.schema_version ?? '—'}
            </span>
            <span className="dc-spacer" />
            <a href="/rsi-cross" className="dc-btn green" style={{ textDecoration: 'none', display: 'inline-block' }}>
              Open workspace
            </a>
          </div>
          {rsiStatus ? (
            <>
              <div className="dc-metrics" style={{ marginBottom: rsiDrops.length > 0 ? 2 : 0 }}>
                <div>
                  <div className="dc-m-label">Latest Bar</div>
                  <div className="dc-m-val">{rsiStatus.latest_date ?? '—'}</div>
                </div>
                <div>
                  <div className="dc-m-label">Futures Store</div>
                  <div className="dc-m-val">
                    {rsiStatus.active_symbols} active · {(rsiStatus.total_bars ?? 0).toLocaleString()} bars
                  </div>
                </div>
                <div>
                  <div className="dc-m-label">Nifty Regime</div>
                  <div className="dc-m-val" style={{
                    color: rsiStatus.nifty?.regime?.startsWith('Above') ? '#4ADE80'
                      : rsiStatus.nifty?.regime?.startsWith('Below') ? '#F87171' : '#94A3B8',
                  }}>
                    {rsiStatus.nifty?.regime ?? '—'}
                  </div>
                </div>
                <div>
                  <div className="dc-m-label">Suspect Drops</div>
                  <div className="dc-m-val" style={{ color: rsiDrops.length > 0 ? '#F59E0B' : '#4ADE80' }}>
                    {rsiDrops.length > 0 ? `${rsiDrops.length} flagged` : 'none flagged'}
                  </div>
                </div>
              </div>
              {rsiDrops.length > 0 && (() => {
                const dropText = rsiDrops.map(d =>
                  `${d.symbol} ${d.date} (${d.return_pct != null ? `${d.return_pct.toFixed(1)}%` : '—'})`,
                )
                const shown = dropText.slice(0, 4).join(' · ')
                const more = dropText.length > 4 ? ` · +${dropText.length - 4} more` : ''
                return (
                  <div className="dc-warn" title={dropText.join(' · ')}>
                    {shown}{more}
                  </div>
                )
              })()}
            </>
          ) : (
            <div style={{ color: '#64748B', fontSize: 10 }}>RSI Cross status unavailable.</div>
          )}
        </section>
      </div>

      {/* Daily Pipeline */}
      <DailyPipelinePanel allStatus={allStatus} />

      {/* Backfill Historical Data — per-engine overall progress + ETA, logs in side drawer */}
      <BackfillPanel
        allStatus={allStatus}
        runHistory={runsData?.runs ?? {}}
        onRunComplete={() => { refetch(); refetchRuns() }}
      />

      {/* Data Backup — manual trigger for backup.ps1 (Phase R1-D1) */}
      <BackupPanel />
    </div>
  )
}
