import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  cancelPlaybookPaperTrade,
  closePlaybookPaperTrade,
  createPlaybookPaperTrade,
  fetchFuturesPlaybook,
  fetchPlaybookPaper,
  fetchPlaybookQuotes,
  fetchReplayJob,
  fetchReplayStatus,
  markPlaybookPaper,
  snapshotPaperJournal,
  startPlaybookReplay,
  type FuturesPlaybookResponse,
  type PaperBookResponse,
  type PlaybookPaperTrade,
  type PlaybookPlan,
  type PlaybookQuote,
  type PlaybookReplayResponse,
  type ReplayJobResponse,
  type ReplayStatusResponse,
  type ReplayStore,
} from '../api/client'
import { T, FS, FW } from '../styles/tokens'

function inr(value: number | null | undefined, decimals = 0): string {
  if (value == null || Number.isNaN(Number(value))) return '—'
  const sign = Number(value) < 0 ? '-' : ''
  const absolute = Math.abs(Number(value))
  return `${sign}₹${absolute.toLocaleString('en-IN', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`
}

function price(value: number | null | undefined): string {
  if (value == null || Number.isNaN(Number(value))) return '—'
  return Number(value).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function errText(err: unknown): string {
  const e = err as { response?: { data?: { detail?: string } }; message?: string }
  return e.response?.data?.detail || e.message || 'Request failed'
}

function directionColor(direction: string): string {
  return direction === 'LONG' ? T.green : T.red
}

function pnlColor(value: number | null | undefined): string {
  if (value == null || value === 0) return T.textSub
  return value > 0 ? T.green : T.red
}

function paperStatusColor(status: string): string {
  if (status === 'OPEN' || status === 'T1_HIT') return T.green
  if (status === 'T2_HIT') return T.green
  if (status === 'STOPPED') return T.red
  if (status === 'ARMED') return T.amber
  return T.muted
}

function StatusPill({ status, color }: { status: string; color: string }) {
  return (
    <span style={{
      color, border: `1px solid ${color}55`, background: `${color}14`,
      borderRadius: 4, padding: '1px 5px', fontSize: 8.5, fontWeight: FW.heavy, whiteSpace: 'nowrap',
    }}>
      {status}
    </span>
  )
}

function PlanCard({
  plan, onPaperTrade, arming, quote,
}: {
  plan: PlaybookPlan
  onPaperTrade: (plan: PlaybookPlan) => void
  arming: boolean
  quote?: PlaybookQuote
}) {
  const dirColor = directionColor(plan.direction)
  const s = plan.sizing
  const livePrice = quote?.price ?? null
  const marketClosed = quote?.market_open === false
  const isLive = Boolean(quote?.live) && !marketClosed
  const dotClass = !quote
    ? 'live-dot live-dot--idle'
    : marketClosed
      ? 'live-dot live-dot--closed'
      : isLive
        ? 'live-dot live-dot--live'
        : 'live-dot live-dot--idle'
  const dotTitle = !quote
    ? 'Quote loading'
    : marketClosed
      ? 'Market closed'
      : isLive
        ? 'Live market quote (NSE MCP)'
        : 'Quote unavailable'
  return (
    <div
      data-testid={`playbook-plan-${plan.symbol}`}
      style={{
        background: T.cell,
        border: `1px solid ${T.border}`,
        borderLeft: `3px solid ${dirColor}`,
        borderRadius: 8,
        padding: 12,
        marginBottom: 10,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 8, flexWrap: 'wrap' }}>
        <Link
          to={`/stocks/${plan.symbol}`}
          style={{ color: T.h1, fontWeight: FW.heavy, fontSize: 15, textDecoration: 'none' }}
        >
          {plan.symbol}
        </Link>
        <span style={{ color: T.muted, fontSize: FS.label }}>{plan.sector}</span>
        <span style={{
          color: dirColor, border: `1px solid ${dirColor}55`, background: `${dirColor}14`,
          borderRadius: 4, padding: '1px 6px', fontSize: 9.5, fontWeight: FW.heavy, letterSpacing: 0.6,
        }}>
          {plan.direction}
        </span>
        <span style={{ color: T.textSub, fontSize: FS.label }}>{plan.setup}</span>
        <span style={{ marginLeft: 'auto', textAlign: 'right' }}>
          <span style={{ color: T.h1, fontWeight: FW.heavy, fontSize: 14 }}>
            {plan.confidence.screening_score.toFixed(0)}
          </span>
          <span style={{ color: T.amber, fontSize: 9.5, marginLeft: 6, fontWeight: FW.bold }}>
            {plan.confidence.grade} · UNCALIBRATED
          </span>
        </span>
      </div>

      <div style={{
        display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(108px, 1fr))',
        gap: 8, marginTop: 10,
      }}>
        <Metric
          label="Live price"
          value={livePrice != null ? price(livePrice) : (quote ? '—' : '…')}
          color={livePrice != null ? T.h1 : T.muted}
          dot={(
            <span
              data-testid={`live-dot-${plan.symbol}`}
              data-live-state={!quote ? 'loading' : marketClosed ? 'closed' : isLive ? 'live' : 'idle'}
              className={dotClass}
              title={dotTitle}
              aria-label={dotTitle}
            />
          )}
        />
        <Metric label="Trigger" value={price(plan.entry.trigger)} color={dirColor} />
        <Metric label="Entry zone" value={`${price(plan.entry.zone_low)}–${price(plan.entry.zone_high)}`} />
        <Metric label="Stop loss" value={price(plan.stop_loss)} color={T.red} sub={`-${plan.stop_distance_pct.toFixed(2)}%`} />
        <Metric label="Target 1 (1.5R)" value={price(plan.targets.t1)} color={T.green} />
        <Metric label="Target 2 (2.5R)" value={price(plan.targets.t2)} color={T.green} />
        <Metric label="Lot / Qty" value={s.lot_size != null ? `${s.lot_size} / ${s.qty ?? 0}` : '—'} sub={s.lots != null ? `${s.lots} lot${s.lots === 1 ? '' : 's'}` : undefined} />
        <Metric label="Risk budget" value={inr(s.risk_budget_inr)} sub={s.max_loss_inr != null ? `max loss ${inr(s.max_loss_inr)}` : undefined} />
        <Metric label="1-lot risk" value={inr(s.one_lot_risk_inr)} sub={s.reward_t1_inr != null ? `T1 reward ${inr(s.reward_t1_inr)}` : undefined} color={!s.tradable ? T.amber : undefined} />
      </div>

      {!s.tradable && (
        <div style={{ color: T.amber, fontSize: 10, marginTop: 8 }}>
          {s.note || 'Not tradable at current risk budget.'}
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10, marginTop: 10 }}>
        <div>
          <div style={{ color: T.muted, fontSize: 9.5, fontWeight: FW.bold, letterSpacing: 1, marginBottom: 4 }}>
            WHY IT QUALIFIED
          </div>
          <ul style={{ margin: 0, paddingLeft: 16, color: T.textSub, fontSize: 10.5, lineHeight: 1.55 }}>
            {plan.rationale.slice(0, 5).map((line, i) => <li key={i}>{line}</li>)}
          </ul>
        </div>
        <div>
          <div style={{ color: T.muted, fontSize: 9.5, fontWeight: FW.bold, letterSpacing: 1, marginBottom: 4 }}>
            INVALIDATION / RISK
          </div>
          <ul style={{ margin: 0, paddingLeft: 16, color: T.muted, fontSize: 10.5, lineHeight: 1.55 }}>
            {plan.invalidation.slice(0, 4).map((line, i) => <li key={i}>{line}</li>)}
          </ul>
        </div>
      </div>

      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', color: T.muted, fontSize: 9.5, marginTop: 9, borderTop: `1px solid ${T.border}`, paddingTop: 7 }}>
        <span>EOD close {price(plan.data.close)}</span>
        <span>ATR {plan.data.atr_14.toFixed(2)} ({plan.data.atr_pct.toFixed(2)}%)</span>
        <span>{plan.data.trend}</span>
        {plan.data.rsi != null && <span>RSI {plan.data.rsi.toFixed(1)}</span>}
        <span>OI {plan.data.fno_oi_signal}</span>
        <span>ROT {plan.data.sector_rotation}</span>
        <button
          type="button"
          data-testid={`paper-trade-${plan.symbol}`}
          onClick={() => onPaperTrade(plan)}
          disabled={!s.tradable || arming}
          title={s.tradable ? 'Arm paper trade at plan trigger (no real order)' : s.note}
          style={{
            marginLeft: 'auto', background: s.tradable ? T.blue : T.panel,
            color: s.tradable ? '#FFFFFF' : T.dim, border: `1px solid ${s.tradable ? T.blue : T.border}`,
            borderRadius: 4, padding: '4px 9px', fontSize: 10, fontWeight: FW.bold,
            cursor: s.tradable && !arming ? 'pointer' : 'not-allowed',
          }}
        >
          {arming ? 'Arming…' : 'Paper Trade'}
        </button>
        <span style={{ color: T.amber }}>PAPER ONLY</span>
      </div>
      <div style={{ color: T.dim, fontSize: 9.5, marginTop: 5, fontStyle: 'italic' }}>
        {plan.confidence.note}
      </div>
    </div>
  )
}

function Metric({ label, value, sub, color, title, dot }: { label: string; value: string; sub?: string; color?: string; title?: string; dot?: ReactNode }) {
  return (
    <div title={title} style={{ background: T.panel, border: `1px solid ${T.border}`, borderRadius: 6, padding: '6px 8px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 5, color: T.muted, fontSize: 8.5, fontWeight: FW.bold, letterSpacing: 0.8, textTransform: 'uppercase' }}>
        {dot}
        {label}
      </div>
      <div style={{ color: color ?? T.text, fontSize: 12, fontWeight: FW.bold, marginTop: 2, fontVariantNumeric: 'tabular-nums' }}>{value}</div>
      {sub && <div style={{ color: T.muted, fontSize: 9, marginTop: 1 }}>{sub}</div>}
    </div>
  )
}

function ContextChip({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <span style={{
      display: 'inline-flex', alignItems: 'baseline', gap: 4,
      background: T.cell, border: `1px solid ${T.border}`, borderRadius: 4,
      padding: '3px 7px', fontSize: 9.5, color: T.muted, whiteSpace: 'nowrap',
    }}>
      <span style={{ fontSize: 8.5, letterSpacing: 0.5, textTransform: 'uppercase' }}>{label}</span>
      <b style={{ color: color ?? T.text, fontSize: 11, fontVariantNumeric: 'tabular-nums' }}>{value}</b>
    </span>
  )
}

function Field({ label, value, onChange, width }: { label: string; value: string; onChange: (value: string) => void; width: number }) {
  return (
    <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <span style={{ color: T.muted, fontSize: 9.5, fontWeight: FW.bold, letterSpacing: 1, textTransform: 'uppercase' }}>{label}</span>
      <input
        value={value}
        onChange={event => onChange(event.target.value)}
        inputMode="decimal"
        style={{
          width, background: T.cell, color: T.text, border: `1px solid ${T.border}`,
          borderRadius: 5, padding: '6px 8px', fontSize: 12,
        }}
      />
    </label>
  )
}

function PaperBookPanel({
  book, refreshing, busyTradeId, message, journalBusy,
  onRefresh, onClose, onCancel, onSnapshotJournal,
}: {
  book?: PaperBookResponse
  refreshing: boolean
  busyTradeId: string | null
  journalBusy: boolean
  message: { tone: 'ok' | 'err'; text: string } | null
  onRefresh: () => void
  onClose: (trade: PlaybookPaperTrade) => void
  onCancel: (trade: PlaybookPaperTrade) => void
  onSnapshotJournal: () => void
}) {
  const summary = book?.summary
  const openTrades = book?.open_trades ?? []
  const closedTrades = book?.closed_trades ?? []
  const guards = book?.guards
  return (
    <section data-testid="paper-book" style={{
      background: T.panel, border: `1px solid ${T.border}`, borderRadius: 8,
      padding: 12, marginBottom: 14,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <div style={{ color: T.textSub, fontSize: FS.label, fontWeight: FW.heavy, letterSpacing: 1.6 }}>
          PAPER BOOK
        </div>
        <span style={{ color: T.muted, fontSize: 9.5 }}>
          Separate from live broker positions (Portfolio) · paper-only lifecycle ARMED → OPEN → T1/T2/SL/SQUARE-OFF
        </span>
        <span style={{ flex: 1 }} />
        {book?.updated_at && <span style={{ color: T.muted, fontSize: 9.5 }}>marked {book.updated_at}</span>}
        <button
          type="button"
          data-testid="paper-journal-button"
          onClick={onSnapshotJournal}
          disabled={journalBusy}
          style={{
            background: T.cell, color: T.textSub, border: `1px solid ${T.border}`,
            borderRadius: 4, padding: '4px 10px', fontSize: 10.5, fontWeight: FW.bold,
            cursor: journalBusy ? 'wait' : 'pointer',
          }}
        >
          {journalBusy ? 'Saving journal…' : 'Save EOD journal'}
        </button>
        <button
          type="button"
          data-testid="paper-mark-button"
          onClick={onRefresh}
          disabled={refreshing}
          style={{
            background: T.cell, color: T.textSub, border: `1px solid ${T.border}`,
            borderRadius: 4, padding: '4px 10px', fontSize: 10.5, fontWeight: FW.bold,
            cursor: refreshing ? 'wait' : 'pointer',
          }}
        >
          {refreshing ? 'Refreshing prices…' : 'Refresh prices'}
        </button>
      </div>

      {guards && (
        <div data-testid="paper-guards" style={{
          marginTop: 8, padding: '6px 9px', borderRadius: 5, fontSize: 10,
          color: guards.kill_switch_active ? T.red : T.muted,
          border: `1px solid ${guards.kill_switch_active ? T.red : T.border}44`,
          background: guards.kill_switch_active ? `${T.red}0F` : T.cell,
          display: 'flex', flexWrap: 'wrap', gap: 10,
        }}>
          <span>Guards: <b style={{ color: T.text }}>{guards.open_trades}/{guards.max_open_trades}</b> open</span>
          <span>today <b style={{ color: T.text }}>{guards.trades_today}/{guards.max_trades_per_day}</b> trades</span>
          <span>open risk <b style={{ color: T.text }}>{inr(guards.open_planned_risk_inr)}</b> / {inr(guards.max_open_risk_inr)}</span>
          <span>day P&L <b style={{ color: pnlColor(guards.today_realized_pnl_inr) }}>{inr(guards.today_realized_pnl_inr)}</b> / -{inr(guards.max_daily_loss_inr)}</span>
          <span>entry cutoff <b style={{ color: T.text }}>{guards.entry_cutoff_ist} IST</b></span>
          <span style={{ color: guards.kill_switch_active ? T.red : T.muted, fontWeight: FW.bold }}>
            kill switch {guards.kill_switch_active ? 'ON' : 'OFF'}
          </span>
        </div>
      )}

      {message && (
        <div
          data-testid="paper-message"
          style={{
            marginTop: 8, padding: '6px 9px', borderRadius: 5, fontSize: 10.5,
            color: message.tone === 'ok' ? T.green : T.red,
            border: `1px solid ${message.tone === 'ok' ? T.green : T.red}44`,
            background: message.tone === 'ok' ? `${T.green}0F` : `${T.red}0F`,
          }}
        >
          {message.text}
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: 8, marginTop: 10 }}>
        <Metric label="Open paper trades" value={`${summary?.open_count ?? 0}`} sub={summary ? `${summary.armed_count} armed · ${summary.active_count} active` : undefined} />
        <Metric label="Unrealized P&L" value={inr(summary?.unrealized_pnl_inr ?? 0)} color={pnlColor(summary?.unrealized_pnl_inr)} />
        <Metric label="Realized P&L" value={inr(summary?.realized_pnl_inr ?? 0)} color={pnlColor(summary?.realized_pnl_inr)} />
        <Metric label="Total paper P&L" value={inr(summary?.total_pnl_inr ?? 0)} color={pnlColor(summary?.total_pnl_inr)} />
        <Metric label="Open planned risk" value={inr(summary?.open_planned_risk_inr ?? 0)} />
        <Metric
          label="Closed edge"
          value={summary?.closed_expectancy_r != null ? `${summary.closed_expectancy_r.toFixed(2)}R` : '—'}
          sub={summary?.closed_win_rate_pct != null ? `${summary.closed_win_rate_pct.toFixed(0)}% win · ${summary.closed_count} closed` : 'no closed trades'}
        />
      </div>

      {openTrades.length === 0 && closedTrades.length === 0 ? (
        <div style={{ color: T.muted, fontSize: 11, marginTop: 10 }}>
          No paper trades yet. Click <b style={{ color: T.textSub }}>Paper Trade</b> on a tradable plan to arm it at its trigger price.
        </div>
      ) : (
        <>
          {openTrades.length > 0 && (
            <div style={{ overflowX: 'auto', marginTop: 11 }}>
              <div style={{ color: T.muted, fontSize: 9.5, fontWeight: FW.bold, letterSpacing: 1, marginBottom: 4 }}>
                OPEN / ARMED PAPER TRADES
              </div>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10.5 }}>
                <thead>
                  <tr style={{ color: T.muted, textAlign: 'left' }}>
                    {['Symbol / Dir', 'Status', 'Trigger / Entry', 'Stop / T1 / T2', 'Qty', 'Last / Source', 'MTM P&L / R', ''].map(h => (
                      <th key={h} style={{ padding: '4px 6px', borderBottom: `1px solid ${T.border}`, fontWeight: FW.medium, fontSize: 9.5 }}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {openTrades.map(trade => (
                    <tr key={trade.id} data-testid={`paper-trade-row-${trade.id}`} style={{ borderBottom: `1px solid ${T.border}` }}>
                      <td style={{ padding: '6px' }}>
                        <b style={{ color: directionColor(trade.direction) }}>{trade.symbol}</b>
                        <span style={{ color: directionColor(trade.direction), marginLeft: 5, fontSize: 9.5 }}>{trade.direction}</span>
                        <div style={{ color: T.muted, fontSize: 9 }}>{trade.id}</div>
                      </td>
                      <td style={{ padding: '6px' }}>
                        <StatusPill status={trade.status} color={paperStatusColor(trade.status)} />
                        {trade.t1_hit && <div style={{ color: T.green, fontSize: 9, marginTop: 2 }}>T1 reached</div>}
                        {trade.confirmation && (
                          <div
                            data-testid={`paper-confirmation-${trade.id}`}
                            title={(trade.confirmation.reasons || []).join(' ') || trade.confirmation.status}
                            style={{
                              fontSize: 9, marginTop: 2,
                              color: trade.confirmation.status === 'CONFIRMED'
                                ? T.green
                                : trade.confirmation.status === 'BLOCKED'
                                  ? T.amber
                                  : T.muted,
                            }}
                          >
                            confirm: {trade.confirmation.status}
                          </div>
                        )}
                      </td>
                      <td style={{ padding: '6px', fontVariantNumeric: 'tabular-nums' }}>
                        {price(trade.entry_trigger)} / {trade.entry_price != null ? price(trade.entry_price) : '—'}
                      </td>
                      <td style={{ padding: '6px', fontVariantNumeric: 'tabular-nums' }}>
                        {price(trade.stop_loss)} / {price(trade.target1)} / {price(trade.target2)}
                      </td>
                      <td style={{ padding: '6px', fontVariantNumeric: 'tabular-nums' }}>
                        {trade.qty}<div style={{ color: T.muted, fontSize: 9 }}>{trade.lots} lot{trade.lots === 1 ? '' : 's'}</div>
                      </td>
                      <td style={{ padding: '6px', fontVariantNumeric: 'tabular-nums' }}>
                        {price(trade.last_price)}
                        <div style={{ color: T.muted, fontSize: 9 }}>{trade.last_price_source ?? 'not marked'}</div>
                      </td>
                      <td style={{ padding: '6px', fontVariantNumeric: 'tabular-nums', color: pnlColor(trade.mtm_pnl) }}>
                        {inr(trade.mtm_pnl)} <span style={{ color: T.muted }}>({trade.mtm_r >= 0 ? '+' : ''}{trade.mtm_r.toFixed(2)}R)</span>
                      </td>
                      <td style={{ padding: '6px', textAlign: 'right' }}>
                        {trade.status === 'ARMED' ? (
                          <button
                            type="button"
                            data-testid={`paper-cancel-${trade.id}`}
                            onClick={() => onCancel(trade)}
                            disabled={busyTradeId === trade.id}
                            style={{ background: T.cell, color: T.muted, border: `1px solid ${T.border}`, borderRadius: 4, padding: '3px 7px', fontSize: 9.5, cursor: 'pointer' }}
                          >
                            Cancel
                          </button>
                        ) : (
                          <button
                            type="button"
                            data-testid={`paper-close-${trade.id}`}
                            onClick={() => onClose(trade)}
                            disabled={busyTradeId === trade.id}
                            style={{ background: `${T.red}18`, color: T.red, border: `1px solid ${T.red}55`, borderRadius: 4, padding: '3px 7px', fontSize: 9.5, cursor: 'pointer' }}
                          >
                            Close
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {closedTrades.length > 0 && (
            <div style={{ overflowX: 'auto', marginTop: 12 }}>
              <div style={{ color: T.muted, fontSize: 9.5, fontWeight: FW.bold, letterSpacing: 1, marginBottom: 4 }}>
                CLOSED / CANCELLED PAPER TRADES
              </div>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10.5 }}>
                <thead>
                  <tr style={{ color: T.muted, textAlign: 'left' }}>
                    {['Symbol / Dir', 'Status', 'Entry / Exit', 'Qty', 'Realized P&L / R', 'Closed'].map(h => (
                      <th key={h} style={{ padding: '4px 6px', borderBottom: `1px solid ${T.border}`, fontWeight: FW.medium, fontSize: 9.5 }}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {closedTrades.slice(0, 20).map(trade => (
                    <tr key={trade.id} data-testid={`paper-closed-row-${trade.id}`} style={{ borderBottom: `1px solid ${T.border}` }}>
                      <td style={{ padding: '6px' }}>
                        <b style={{ color: directionColor(trade.direction) }}>{trade.symbol}</b>
                        <span style={{ color: directionColor(trade.direction), marginLeft: 5, fontSize: 9.5 }}>{trade.direction}</span>
                      </td>
                      <td style={{ padding: '6px' }}>
                        <StatusPill status={trade.status} color={paperStatusColor(trade.status)} />
                        <div style={{ color: T.muted, fontSize: 9 }}>{trade.exit_reason ?? ''}</div>
                      </td>
                      <td style={{ padding: '6px', fontVariantNumeric: 'tabular-nums' }}>
                        {trade.entry_price != null ? price(trade.entry_price) : '—'} / {price(trade.exit_price)}
                      </td>
                      <td style={{ padding: '6px' }}>{trade.qty}</td>
                      <td style={{ padding: '6px', fontVariantNumeric: 'tabular-nums', color: pnlColor(trade.realized_pnl) }}>
                        {inr(trade.realized_pnl)}
                        {trade.realized_r != null && <span style={{ color: T.muted }}> ({trade.realized_r >= 0 ? '+' : ''}{trade.realized_r.toFixed(2)}R)</span>}
                        {trade.costs_inr != null && trade.costs_inr > 0 && (
                          <div style={{ color: T.muted, fontSize: 9 }}>costs {inr(trade.costs_inr)}</div>
                        )}
                      </td>
                      <td style={{ padding: '6px', color: T.muted, fontSize: 9.5 }}>{trade.closed_at ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  )
}

function ReplayPanel({
  status, replay, running, message, onRun, store, onStoreChange,
}: {
  status?: ReplayStatusResponse
  replay: PlaybookReplayResponse | null
  running: boolean
  message: { tone: 'ok' | 'err'; text: string } | null
  onRun: () => void
  store: ReplayStore
  onStoreChange: (store: ReplayStore) => void
}) {
  const coverage = status?.coverage ?? []
  const summary = replay?.paper_summary
  const trades = replay?.paper_trades ?? []
  return (
    <section data-testid="replay-lab" style={{
      background: T.panel, border: `1px solid ${T.border}`, borderRadius: 8,
      padding: 12, marginBottom: 14,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <div style={{ color: T.textSub, fontSize: FS.label, fontWeight: FW.heavy, letterSpacing: 1.6 }}>
          REPLAY / BACKTEST LAB
        </div>
        <span style={{
          color: T.amber, border: `1px solid ${T.amber}55`, background: `${T.amber}14`,
          borderRadius: 4, padding: '1px 6px', fontSize: 9, fontWeight: FW.heavy,
        }}>
          REPLAY ONLY · UNCALIBRATED
        </span>
        <span style={{ color: T.muted, fontSize: 9.5 }}>
          Legacy ORB+VWAP on stored intraday bars → Paper Book lifecycle statuses · never writes the live paper book
        </span>
        <span style={{ flex: 1 }} />
        <div data-testid="replay-store-toggle" style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
          {([['real_futures', 'Real NFO futures'], ['proxy', 'Legacy equity_proxy']] as [ReplayStore, string][]).map(([key, label]) => {
            const active = store === key
            return (
              <button
                key={key}
                type="button"
                data-testid={`replay-store-${key}`}
                disabled={running}
                onClick={() => onStoreChange(key)}
                style={{
                  background: active ? `${T.blue}22` : T.cell,
                  color: active ? T.blue : T.muted,
                  border: `1px solid ${active ? T.blue : T.border}`,
                  borderRadius: 4, padding: '3px 8px', fontSize: 9.5,
                  fontWeight: active ? FW.heavy : FW.medium,
                  cursor: running ? 'not-allowed' : 'pointer',
                }}
              >
                {label}
              </button>
            )
          })}
        </div>
        <button
          type="button"
          data-testid="replay-run-button"
          onClick={onRun}
          disabled={running}
          style={{
            background: T.blue, color: '#FFFFFF', border: `1px solid ${T.blue}`,
            borderRadius: 4, padding: '4px 10px', fontSize: 10.5, fontWeight: FW.bold,
            cursor: running ? 'wait' : 'pointer',
          }}
        >
          {running ? 'Running replay…' : 'Run 5m replay'}
        </button>
      </div>

      {message && (
        <div
          data-testid="replay-message"
          style={{
            marginTop: 8, padding: '6px 9px', borderRadius: 5, fontSize: 10.5,
            color: message.tone === 'ok' ? T.green : T.red,
            border: `1px solid ${message.tone === 'ok' ? T.green : T.red}44`,
            background: message.tone === 'ok' ? `${T.green}0F` : `${T.red}0F`,
          }}
        >
          {message.text}
        </div>
      )}

      <div data-testid="replay-coverage" style={{ color: T.muted, fontSize: 10, marginTop: 8 }}>
        {coverage.length === 0 ? (
          <>No intraday bars in the local store yet. Ingest broker-MCP 5m/15m history via{' '}
            <code>POST /api/futures-playbook/replay/ingest</code>; replay stays honest until bars exist.</>
        ) : (
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {coverage.slice(0, 8).map(row => (
              <span key={`${row.symbol}-${row.interval}`} style={{
                background: T.cell, border: `1px solid ${T.border}`, borderRadius: 4, padding: '2px 6px',
              }}>
                <b style={{ color: T.text }}>{row.symbol}</b> {row.interval} · {row.rows} bars · {row.sessions} session{row.sessions === 1 ? '' : 's'}{' '}
                {row.start === row.end ? row.start : `${row.start}→${row.end}`}
                {row.sources.some(s => s.includes('equity_proxy')) ? ' · equity_proxy' : ''}
                {row.sources.some(s => s.includes(':futures:')) ? ' · futures' : ''}
              </span>
            ))}
            {coverage.length > 8 && <span>+{coverage.length - 8} more</span>}
          </div>
        )}
      </div>

      {replay && (
        <div data-testid="replay-result" style={{ marginTop: 10 }}>
          {replay.available ? (
            <>
              <div style={{ color: T.muted, fontSize: 9.5, marginBottom: 6 }}>
                {replay.store === 'real_futures' ? 'Real NFO futures' : 'Legacy equity_proxy'} ·{' '}
                {replay.generated_at} · {replay.bars.rows} bars · {replay.bars.sessions} sessions ·{' '}
                {replay.bars.start} → {replay.bars.end} ·{' '}
                {replay.qty_mode === 'actual_fno_contract_lot_size_1_lot'
                  ? 'qty = actual F&O contract lot size per symbol (1 lot/trade)'
                  : `fixed qty ${replay.qty_per_trade ?? '—'}/trade (override)`}
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 8 }}>
                <Metric label="Replay trades" value={`${summary?.total_trades ?? 0}`} sub={summary ? `${summary.long_trades}L · ${summary.short_trades}S` : undefined} />
                <Metric label="Win rate" value={summary?.win_rate_pct != null ? `${summary.win_rate_pct.toFixed(1)}%` : '—'} sub={summary ? `${summary.wins}W · ${summary.losses}L` : undefined} />
                <Metric label="Total R" value={summary?.total_r != null ? `${summary.total_r >= 0 ? '+' : ''}${summary.total_r.toFixed(2)}R` : '—'} color={pnlColor(summary?.total_r)} />
                <Metric label="Expectancy" value={summary?.expectancy_r != null ? `${summary.expectancy_r >= 0 ? '+' : ''}${summary.expectancy_r.toFixed(2)}R` : '—'} color={pnlColor(summary?.expectancy_r)} />
                <Metric label="Replay net P&L" value={inr(summary?.net_pnl_inr ?? 0)} color={pnlColor(summary?.net_pnl_inr)} sub="after slippage+fees" />
                <Metric label="Max drawdown" value={summary?.max_drawdown_r != null ? `${summary.max_drawdown_r.toFixed(2)}R` : '—'} />
              </div>
              {trades.length > 0 && (
                <div style={{ overflowX: 'auto', marginTop: 10 }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
                    <thead>
                      <tr style={{ color: T.muted, textAlign: 'left' }}>
                        {['Symbol / Dir', 'Status', 'Entry / Exit', 'Qty', 'Net R / P&L', 'Date'].map(h => (
                          <th key={h} style={{ padding: '4px 6px', borderBottom: `1px solid ${T.border}`, fontWeight: FW.medium, fontSize: 9 }}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {trades.slice(0, 12).map(t => (
                        <tr key={t.id} data-testid={`replay-trade-row-${t.id}`} style={{ borderBottom: `1px solid ${T.border}` }}>
                          <td style={{ padding: '5px 6px' }}>
                            <b style={{ color: directionColor(t.direction) }}>{t.symbol}</b>{' '}
                            <span style={{ color: directionColor(t.direction), fontSize: 9 }}>{t.direction}</span>
                          </td>
                          <td style={{ padding: '5px 6px' }}>
                            <StatusPill status={t.status} color={paperStatusColor(t.status)} />
                            <span style={{ color: T.muted, fontSize: 9, marginLeft: 4 }}>{t.exit_reason}</span>
                          </td>
                          <td style={{ padding: '5px 6px', fontVariantNumeric: 'tabular-nums' }}>{price(t.entry_price)} / {price(t.exit_price)}</td>
                          <td style={{ padding: '5px 6px', fontVariantNumeric: 'tabular-nums' }}>
                            {t.qty}
                            <div style={{ color: T.muted, fontSize: 9 }}>1 lot</div>
                          </td>
                          <td style={{ padding: '5px 6px', fontVariantNumeric: 'tabular-nums', color: pnlColor(t.realized_pnl) }}>
                            {t.realized_r >= 0 ? '+' : ''}{t.realized_r.toFixed(2)}R · {inr(t.realized_pnl)}
                          </td>
                          <td style={{ padding: '5px 6px', color: T.muted, fontSize: 9.5 }}>{t.created_at.slice(0, 10)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          ) : (
            <div style={{ color: T.amber, fontSize: 10.5 }}>
              Last replay had no bars: {(replay.warnings || []).join(' ')}
            </div>
          )}
          {replay.warnings && replay.warnings.length > 0 && replay.available && (
            <div style={{ color: T.muted, fontSize: 9.5, marginTop: 7, lineHeight: 1.45 }}>
              {replay.warnings.join(' · ')}
            </div>
          )}
        </div>
      )}
    </section>
  )
}

function SidePanel({
  title, plans, testId, accent, onPaperTrade, armingSymbol, quotes,
}: {
  title: string
  plans: PlaybookPlan[]
  testId: string
  accent: string
  onPaperTrade: (plan: PlaybookPlan) => void
  armingSymbol: string | null
  quotes?: Record<string, PlaybookQuote>
}) {
  return (
    <section data-testid={testId} style={{ minWidth: 0 }}>
      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        padding: '8px 12px', borderBottom: `1px solid ${T.border}`, borderTop: `2px solid ${accent}`,
        background: T.panel, borderRadius: '8px 8px 0 0',
      }}>
        <span style={{ color: T.textSub, fontSize: FS.label, fontWeight: FW.heavy, letterSpacing: 1.6 }}>{title}</span>
        <span style={{ color: accent, fontSize: FS.label, fontWeight: FW.bold }}>{plans.length}</span>
      </div>
      <div style={{ background: T.panel, border: `1px solid ${T.border}`, borderTop: 'none', borderRadius: '0 0 8px 8px', padding: 10 }}>
        {plans.length === 0 ? (
          <div style={{ color: T.muted, fontSize: 11, padding: 10 }}>
            No qualifying {title.toLowerCase()} setups at the current score/liquidity/ATR filters.
          </div>
        ) : plans.map(plan => (
          <PlanCard
            key={`${plan.direction}-${plan.symbol}`}
            plan={plan}
            onPaperTrade={onPaperTrade}
            arming={armingSymbol === `${plan.direction}-${plan.symbol}`}
            quote={quotes?.[plan.symbol]}
          />
        ))}
      </div>
    </section>
  )
}

export function FuturesPlaybookPage() {
  const qc = useQueryClient()
  const [capitalInput, setCapitalInput] = useState('1000000')
  const [riskInput, setRiskInput] = useState('0.5')
  const [perSideInput, setPerSideInput] = useState('3')
  const [applied, setApplied] = useState({ capital: 1_000_000, riskPct: 0.5, perSide: 3 })
  const [paperMessage, setPaperMessage] = useState<{ tone: 'ok' | 'err'; text: string } | null>(null)
  const [armingKey, setArmingKey] = useState<string | null>(null)
  const [busyTradeId, setBusyTradeId] = useState<string | null>(null)
  const [replayMessage, setReplayMessage] = useState<{ tone: 'ok' | 'err'; text: string } | null>(null)
  const [replayResult, setReplayResult] = useState<PlaybookReplayResponse | null>(null)
  const [replayJobId, setReplayJobId] = useState<string | null>(null)
  const [replayStore, setReplayStore] = useState<ReplayStore>('real_futures')

  const { data, isLoading, isFetching, error, refetch } = useQuery<FuturesPlaybookResponse>({
    queryKey: ['futures-playbook', applied.capital, applied.riskPct, applied.perSide],
    queryFn: () => fetchFuturesPlaybook({
      capital: applied.capital,
      risk_pct: applied.riskPct,
      per_side: applied.perSide,
    }),
    staleTime: 60_000,
  })

  const planSymbols = data
    ? Array.from(new Set([...data.longs, ...data.shorts].map(plan => plan.symbol))).sort()
    : []
  const symbolsKey = planSymbols.join(',')
  const quotesQ = useQuery({
    queryKey: ['playbook-quotes', symbolsKey],
    queryFn: () => fetchPlaybookQuotes(planSymbols),
    enabled: planSymbols.length > 0,
    staleTime: 5_000,
    refetchInterval: 10_000,
    refetchIntervalInBackground: true,
  })
  const liveQuotes = quotesQ.data?.quotes

  const paperQ = useQuery<PaperBookResponse>({
    queryKey: ['playbook-paper'],
    queryFn: fetchPlaybookPaper,
    staleTime: 15_000,
  })

  const replayStatusQ = useQuery<ReplayStatusResponse>({
    queryKey: ['playbook-replay-status', replayStore],
    queryFn: () => fetchReplayStatus(replayStore),
    staleTime: 30_000,
  })
  const replay = replayResult ?? replayStatusQ.data?.last_replay ?? null

  const replayJobQ = useQuery<ReplayJobResponse>({
    queryKey: ['playbook-replay-job', replayJobId],
    queryFn: () => fetchReplayJob(replayJobId as string),
    enabled: Boolean(replayJobId),
    refetchInterval: query => {
      const data = query.state.data
      return data && data.status === 'running' ? 2000 : false
    },
    staleTime: 0,
    gcTime: 0,
  })

  useEffect(() => {
    const job = replayJobQ.data
    if (!job || !replayJobId) return
    if (job.status === 'done' && job.result) {
      const result = job.result
      setReplayResult(result)
      setReplayJobId(null)
      void qc.invalidateQueries({ queryKey: ['playbook-replay-status'] })
      setReplayMessage(result.available
        ? { tone: 'ok', text: `Replay completed: ${result.paper_summary.total_trades} trade(s), ${result.paper_summary.total_r >= 0 ? '+' : ''}${result.paper_summary.total_r.toFixed(2)}R.` }
        : { tone: 'err', text: (result.warnings || []).join(' ') || 'Replay found no stored intraday bars.' })
    } else if (job.status === 'failed') {
      setReplayJobId(null)
      setReplayMessage({ tone: 'err', text: job.error || 'Replay failed.' })
    }
  }, [replayJobQ.data, replayJobId, qc])

  const replayMut = useMutation({
    mutationFn: () => startPlaybookReplay({ interval: '5m', store: replayStore }),
    onSuccess: job => {
      setReplayJobId(job.job_id)
      setReplayMessage({ tone: 'ok', text: 'Replay started in background. Results will appear automatically when done.' })
    },
    onError: err => setReplayMessage({ tone: 'err', text: errText(err) }),
  })
  const replayRunning = replayMut.isPending || Boolean(replayJobId)

  const journalMut = useMutation({
    mutationFn: snapshotPaperJournal,
    onSuccess: data => setPaperMessage({ tone: 'ok', text: `EOD journal saved for ${data.date} (${data.trade_count} paper trade(s)).` }),
    onError: err => setPaperMessage({ tone: 'err', text: errText(err) }),
  })

  const createMut = useMutation({
    mutationFn: (plan: PlaybookPlan) => createPlaybookPaperTrade({
      symbol: plan.symbol,
      direction: plan.direction,
      capital: applied.capital,
      risk_pct: applied.riskPct,
      per_side: applied.perSide,
    }),
    onMutate: plan => setArmingKey(`${plan.direction}-${plan.symbol}`),
    onSuccess: trade => {
      setPaperMessage({ tone: 'ok', text: `Paper trade armed: ${trade.symbol} ${trade.direction} · ${trade.id}` })
      void qc.invalidateQueries({ queryKey: ['playbook-paper'] })
    },
    onError: err => setPaperMessage({ tone: 'err', text: errText(err) }),
    onSettled: () => setArmingKey(null),
  })

  const markMut = useMutation({
    mutationFn: () => markPlaybookPaper(),
    onSuccess: book => {
      qc.setQueryData(['playbook-paper'], book)
      const staleNote = book.warnings && book.warnings.length > 0 ? ` · ${book.warnings.join(' ')}` : ''
      setPaperMessage({ tone: 'ok', text: `Paper book marked at ${book.updated_at}.${staleNote}` })
    },
    onError: err => setPaperMessage({ tone: 'err', text: errText(err) }),
  })

  const closeMut = useMutation({
    mutationFn: (tradeId: string) => closePlaybookPaperTrade(tradeId),
    onMutate: tradeId => setBusyTradeId(tradeId),
    onSuccess: book => {
      qc.setQueryData(['playbook-paper'], book)
      setPaperMessage({ tone: 'ok', text: `Paper trade closed.` })
    },
    onError: err => setPaperMessage({ tone: 'err', text: errText(err) }),
    onSettled: () => setBusyTradeId(null),
  })

  const cancelMut = useMutation({
    mutationFn: (tradeId: string) => cancelPlaybookPaperTrade(tradeId),
    onMutate: tradeId => setBusyTradeId(tradeId),
    onSuccess: book => {
      qc.setQueryData(['playbook-paper'], book)
      setPaperMessage({ tone: 'ok', text: `Armed paper trade cancelled.` })
    },
    onError: err => setPaperMessage({ tone: 'err', text: errText(err) }),
    onSettled: () => setBusyTradeId(null),
  })

  function apply(event: FormEvent) {
    event.preventDefault()
    const capital = Math.max(10_000, Number.parseFloat(capitalInput) || 1_000_000)
    const riskPct = Math.min(5, Math.max(0.05, Number.parseFloat(riskInput) || 0.5))
    const perSide = Math.min(5, Math.max(1, Number.parseInt(perSideInput, 10) || 3))
    setApplied({ capital, riskPct, perSide })
  }

  const errorMessage = (() => {
    if (!error) return ''
    const e = error as { response?: { data?: { detail?: string } }; message?: string }
    return e.response?.data?.detail || e.message || 'Failed to load playbook'
  })()

  return (
    <div data-testid="futures-playbook-page" style={{ padding: 16, maxWidth: 1500, margin: '0 auto' }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap', marginBottom: 12 }}>
        <div>
          <h1 style={{ margin: 0, color: T.h1, fontSize: 18, fontWeight: FW.heavy, letterSpacing: 1.4 }}>
            TODAY&apos;S FUTURES PLAYBOOK
          </h1>
          <div style={{ color: T.muted, fontSize: FS.label, marginTop: 3 }}>
            EOD screening → risk-sized long/short stock-futures plans · intraday 5m/15m confirmation required
          </div>
        </div>
        <span style={{ flex: 1 }} />
        <span style={{
          color: T.amber, border: `1px solid ${T.amber}55`, background: `${T.amber}14`,
          borderRadius: 4, padding: '3px 8px', fontSize: 10, fontWeight: FW.heavy, letterSpacing: 0.8,
        }}>
          UNCALIBRATED · PAPER ONLY
        </span>
        <button
          onClick={() => { void refetch(); void quotesQ.refetch() }}
          disabled={isFetching}
          style={{
            background: T.cell, color: T.textSub, border: `1px solid ${T.border}`,
            borderRadius: 5, padding: '5px 12px', fontSize: 11, cursor: 'pointer', fontWeight: FW.bold,
          }}
        >
          {isFetching ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>

      <form onSubmit={apply} style={{
        background: T.panel, border: `1px solid ${T.border}`, borderRadius: 8,
        padding: '10px 12px', marginBottom: 12,
      }}>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <Field label="Capital (₹)" value={capitalInput} onChange={setCapitalInput} width={150} />
            <Field label="Risk / trade (%)" value={riskInput} onChange={setRiskInput} width={100} />
            <Field label="Candidates / side" value={perSideInput} onChange={setPerSideInput} width={100} />
            <button type="submit" style={{
              background: T.green, color: '#04120A', border: 'none', borderRadius: 5,
              padding: '7px 16px', fontSize: 12, fontWeight: FW.heavy, cursor: 'pointer',
            }}>
              Build Playbook
            </button>
          </div>

          {data && (
            <div
              data-testid="playbook-context"
              style={{
                flex: 1, minWidth: 300, display: 'flex', flexWrap: 'wrap',
                alignItems: 'center', justifyContent: 'flex-end', gap: 7,
              }}
            >
              <span style={{
                display: 'inline-flex', alignItems: 'center', gap: 5,
                color: T.amber, background: `${T.amber}14`, border: `1px solid ${T.amber}44`,
                borderRadius: 4, padding: '3px 7px', fontSize: 10, fontWeight: FW.heavy,
              }}>
                <span style={{ color: T.muted, fontWeight: FW.medium }}>REGIME</span>
                {data.market_context.regime}
              </span>
              <ContextChip
                label="Smart Money"
                value={data.market_context.smart_money_score != null ? data.market_context.smart_money_score.toFixed(2) : '—'}
                color={data.market_context.smart_money_score != null && data.market_context.smart_money_score >= 0 ? T.green : T.red}
              />
              <ContextChip label="Tech" value={data.as_of.technical ?? '—'} />
              <ContextChip
                label="F&O"
                value={data.as_of.fno ?? '—'}
                color={data.as_of.fno && data.as_of.fno !== data.as_of.technical ? T.amber : T.text}
              />
              <ContextChip label="Universe" value={`${data.universe_eligible}/${data.universe_scanned}`} />
              <ContextChip label="Long scored" value={String(data.scored_long)} color={T.green} />
              <ContextChip label="Short scored" value={String(data.scored_short)} color={T.red} />
            </div>
          )}
        </div>

        {data && (
          <>
            <div style={{
              display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center',
              borderTop: `1px solid ${T.border}`, marginTop: 9, paddingTop: 7,
              fontSize: 9.5, color: T.muted,
            }}>
              <span>
                Risk / trade <b style={{ color: T.text }}>{inr(data.inputs.risk_budget_inr)}</b>
                <span style={{ color: T.muted }}> ({data.inputs.risk_per_trade_pct}% of {inr(data.inputs.capital)})</span>
              </span>
              <span>Sizing = risk budget ÷ (stop distance × lot size) · margin excluded</span>
              {data.as_of.generated_at && (
                <span style={{ marginLeft: 'auto' }}>Generated {data.as_of.generated_at}</span>
              )}
            </div>
            <div
              data-testid="playbook-warnings"
              style={{ fontSize: 9.5, color: T.muted, marginTop: 5, lineHeight: 1.45 }}
            >
              <span style={{ color: T.amber, fontWeight: FW.bold }}>PAPER ONLY · </span>
              {data.warnings.join(' · ')}
            </div>
          </>
        )}
      </form>

      <PaperBookPanel
        book={paperQ.data}
        refreshing={markMut.isPending}
        journalBusy={journalMut.isPending}
        busyTradeId={busyTradeId}
        message={paperMessage}
        onRefresh={() => markMut.mutate()}
        onClose={trade => closeMut.mutate(trade.id)}
        onCancel={trade => cancelMut.mutate(trade.id)}
        onSnapshotJournal={() => journalMut.mutate()}
      />

      <ReplayPanel
        status={replayStatusQ.data}
        replay={replay}
        running={replayRunning}
        message={replayMessage}
        store={replayStore}
        onStoreChange={nextStore => {
          setReplayStore(nextStore)
          setReplayResult(null)
          setReplayMessage(null)
        }}
        onRun={() => replayMut.mutate()}
      />

      {isLoading && <div style={{ color: T.muted, padding: 24 }}>Building today&apos;s futures playbook…</div>}
      {errorMessage && !isLoading && (
        <div style={{ color: T.red, background: `${T.red}12`, border: `1px solid ${T.red}44`, borderRadius: 8, padding: 12 }}>
          {errorMessage}
        </div>
      )}

      {data && (
        <>
          {data.no_trade ? (
            <div data-testid="playbook-no-trade" style={{
              background: T.panel, border: `1px solid ${T.border}`, borderRadius: 8,
              padding: 24, textAlign: 'center',
            }}>
              <div style={{ color: T.amber, fontSize: 18, fontWeight: FW.heavy, letterSpacing: 1.5 }}>NO TRADE</div>
              <div style={{ color: T.textSub, fontSize: 12, marginTop: 8 }}>
                {data.no_trade_reason || 'No qualifying setups. Staying flat is a valid decision.'}
              </div>
            </div>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: 14 }}>
              <SidePanel
                title="LONG CANDIDATES"
                plans={data.longs}
                testId="playbook-longs"
                accent={T.green}
                onPaperTrade={plan => createMut.mutate(plan)}
                armingSymbol={armingKey}
                quotes={liveQuotes}
              />
              <SidePanel
                title="SHORT CANDIDATES"
                plans={data.shorts}
                testId="playbook-shorts"
                accent={T.red}
                onPaperTrade={plan => createMut.mutate(plan)}
                armingSymbol={armingKey}
                quotes={liveQuotes}
              />
            </div>
          )}
        </>
      )}
    </div>
  )
}
