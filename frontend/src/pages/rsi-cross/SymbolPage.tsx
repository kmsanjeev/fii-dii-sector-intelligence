import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { fetchRsiCrossStatus, fetchRsiCrossSymbol } from '../../api/rsiCross'
import { fetchChartOhlcv, SharedPriceChart, type TF } from '../../components/platform/SharedPriceChart'
import {
  Card, ErrorBox, LoadingBox, Pill, RC, RsiCrossHeader, WarningBanner,
  ageText, changeColor, fmtNum, fmtPct, fmtVol, signalColor, suspectMap, suspectTitle,
} from './shared'

const DAILY_TFS: TF[] = ['1D', '1W', '1M', '3M']

function Metric({ label, value, color, sub }: { label: string; value: string; color?: string; sub?: string }) {
  return (
    <div style={{ background: RC.cell, border: `1px solid ${RC.border}`, borderRadius: 6, padding: '7px 9px', minWidth: 96 }}>
      <div style={{ fontSize: 10, fontWeight: 700, letterSpacing: 0.7, textTransform: 'uppercase', color: RC.muted }}>{label}</div>
      <div style={{ fontSize: 17, fontWeight: 800, color: color ?? RC.text, fontFamily: 'monospace', lineHeight: 1.25 }}>{value}</div>
      {sub && <div style={{ fontSize: 10, color: RC.dim }}>{sub}</div>}
    </div>
  )
}

export function RsiCrossSymbolPage() {
  const { slug = '' } = useParams<{ slug: string }>()
  const [timeframe, setTimeframe] = useState<TF>('1D')

  const statusQ = useQuery({ queryKey: ['rsi-cross-status'], queryFn: fetchRsiCrossStatus, staleTime: 60_000 })
  const detailQ = useQuery({
    queryKey: ['rsi-cross-symbol', slug],
    queryFn: () => fetchRsiCrossSymbol(slug, '1D'),
    enabled: Boolean(slug),
    staleTime: 60_000,
    retry: 1,
  })
  const detail = detailQ.data
  const symbol = detail?.record?.symbol ?? ''
  const chartQ = useQuery({
    queryKey: ['rsi-cross-chart', symbol, timeframe],
    queryFn: () => fetchChartOhlcv(symbol, timeframe, 'rsi_futures'),
    enabled: Boolean(symbol),
    staleTime: 5 * 60_000,
    retry: 1,
  })

  const status = statusQ.data
  const suspects = suspectMap(status)
  const drops = symbol ? suspects.get(symbol) : undefined

  const errorStatus = (detailQ.error as { response?: { status?: number } } | null)?.response?.status
  const notFound = errorStatus === 404

  return (
    <div>
      <RsiCrossHeader />
      <WarningBanner status={status} />

      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10, fontSize: 11 }}>
        <Link to="/rsi-cross/screener" style={{ color: RC.blue, textDecoration: 'none' }}>← Back to Screener</Link>
        <span style={{ color: RC.dim }}>/</span>
        <Link to="/rsi-cross" style={{ color: RC.muted, textDecoration: 'none' }}>Market Desk</Link>
        <span style={{ color: RC.dim }}>/</span>
        <span style={{ color: RC.text, fontFamily: 'monospace' }}>{slug}</span>
      </div>

      {detailQ.isLoading && !detail && <LoadingBox label={`Loading ${slug}…`} />}
      {detailQ.isError && !detail && (
        notFound
          ? <ErrorBox message={`No RSI Cross symbol found for “${slug}”.`} />
          : <ErrorBox message={(detailQ.error as Error)?.message ?? 'Symbol detail request failed'} onRetry={() => detailQ.refetch()} />
      )}

      {detail && (
        <>
          {/* Symbol header + metrics */}
          <Card style={{ marginBottom: 12 }} bodyStyle={{ padding: '11px 14px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 10 }}>
              <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
                <span style={{ fontSize: 22, fontWeight: 900, color: RC.h1, fontFamily: 'monospace', letterSpacing: 0.5 }}>{detail.record.symbol}</span>
                <span style={{ fontSize: 11, color: RC.sub }}>{detail.record.sector}</span>
                {detail.record.theme && <Pill label={detail.record.theme} color={RC.blue} />}
              </div>
              <div style={{ display: 'flex', alignItems: 'baseline', gap: 8, marginLeft: 8 }}>
                <span style={{ fontSize: 21, fontWeight: 900, color: RC.h1, fontFamily: 'monospace' }}>
                  ₹{fmtNum(detail.row.close)}
                </span>
                <span style={{ fontSize: 12, fontWeight: 700, fontFamily: 'monospace', color: changeColor(detail.row.change_1d_pct) }}>
                  {fmtPct(detail.row.change_1d_pct)}
                </span>
                <span style={{ fontSize: 10, color: RC.muted }}>futures close {detail.row.date ?? '—'}</span>
              </div>
              {drops?.length ? <Pill label={`⚠ ${drops.length} CA suspect`} color={RC.amber} title={suspectTitle(drops)} /> : null}
            </div>

            {drops?.length ? (
              <div style={{ marginBottom: 10, padding: '6px 9px', borderRadius: 5, border: `1px solid ${RC.amber}55`, background: RC.amber + '0D', fontSize: 10, color: RC.amber }}>
                Possible unadjusted corporate action for {symbol}:{' '}
                {drops.map(d => `${d.date} ${d.return_pct.toFixed(1)}%`).join(' · ')} — RSI/MA for this symbol may be distorted until corporate actions are refreshed.
              </div>
            ) : null}

            <div style={{ display: 'flex', gap: 7, flexWrap: 'wrap' }}>
              <Metric label="RSI(14)" value={fmtNum(detail.row.rsi)} color={detail.row.rsi != null && detail.row.rsi > 70 ? RC.amber : detail.row.rsi != null && detail.row.rsi < 30 ? RC.blue : RC.text} />
              <Metric label="RSI-MA(14)" value={fmtNum(detail.row.rsi_ma)} color={RC.muted} />
              <Metric label="RSI Gap" value={detail.row.rsi_gap != null ? `${detail.row.rsi_gap >= 0 ? '+' : ''}${detail.row.rsi_gap.toFixed(2)}` : '—'} color={changeColor(detail.row.rsi_gap)} />
              <Metric label="RSI Chg" value={detail.row.rsi_change != null ? `${detail.row.rsi_change >= 0 ? '+' : ''}${detail.row.rsi_change.toFixed(2)}` : '—'} color={changeColor(detail.row.rsi_change)} />
              <Metric
                label="Signal"
                value={detail.row.signal}
                color={signalColor(detail.row.signal_key)}
                sub={detail.row.bars_since_cross != null ? `cross ${ageText(detail.row.bars_since_cross)}` : undefined}
              />
              <Metric label="Chg 5D" value={fmtPct(detail.row.change_5d_pct)} color={changeColor(detail.row.change_5d_pct)} />
              <Metric
                label="OI · ΔOI%"
                value={detail.row.oi_roll ? 'ROLL' : fmtVol(detail.row.oi)}
                color={detail.row.oi_roll ? RC.amber : RC.text}
                sub={detail.row.oi_roll ? 'ΔOI% suppressed on roll' : detail.row.oi_change_pct != null ? fmtPct(detail.row.oi_change_pct, 1) : undefined}
              />
              <Metric label="Volume" value={fmtVol(detail.row.volume)} sub={detail.row.volume_change_pct != null ? fmtPct(detail.row.volume_change_pct, 1) : undefined} />
              <Metric
                label="52W Position"
                value={detail.row.pos_52w != null ? `${Math.round(detail.row.pos_52w)}%` : '—'}
                sub={detail.row.high_52w != null && detail.row.low_52w != null ? `${fmtNum(detail.row.low_52w)} – ${fmtNum(detail.row.high_52w)}` : undefined}
              />
              <Metric label="Nifty Regime" value={status?.nifty?.regime?.replace(' SMA200', '') ?? detail.row.nifty_regime} color={status?.nifty?.regime?.includes('Above') ? RC.green : status?.nifty?.regime?.includes('Below') ? RC.red : RC.muted} sub={detail.row.nifty_regime} />
            </div>
          </Card>

          {/* Shared in-page chart (same lightweight-charts component as StocksPage) */}
          <div style={{ marginBottom: 12 }}>
            <SharedPriceChart
              symbol={detail.record.symbol}
              mode="rsi_futures"
              timeframe={timeframe}
              onTimeframeChange={next => { if (DAILY_TFS.includes(next)) setTimeframe(next) }}
              ohlcv={chartQ.data}
              isLoading={chartQ.isLoading}
              isError={chartQ.isError}
              errorMessage={(chartQ.error as Error)?.message}
              height={430}
              showRsiPane
              showFullChart={false}
            />
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: 12 }}>
            <Card title={`Recent RSI crosses (${timeframe})`} bodyStyle={{ padding: 0 }}>
              {detail.recent_crosses?.length ? (
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
                  <thead>
                    <tr style={{ borderBottom: `1px solid ${RC.border}` }}>
                      {['Date', 'Close', 'RSI', 'RSI-MA', 'Cross'].map(label => (
                        <th key={label} style={{ textAlign: 'left', padding: '5px 9px', fontSize: 10, fontWeight: 800, color: RC.muted, textTransform: 'uppercase', letterSpacing: 0.6 }}>{label}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {detail.recent_crosses.map((cross, i) => (
                      <tr key={`${cross.date}-${cross.direction}-${i}`} style={{ borderBottom: `1px solid ${RC.border}55` }}>
                        <td style={{ padding: '5px 9px', fontFamily: 'monospace', color: RC.text }}>{cross.date}</td>
                        <td style={{ padding: '5px 9px', fontFamily: 'monospace', color: RC.sub }}>{fmtNum(cross.close)}</td>
                        <td style={{ padding: '5px 9px', fontFamily: 'monospace', color: RC.sub }}>{fmtNum(cross.rsi)}</td>
                        <td style={{ padding: '5px 9px', fontFamily: 'monospace', color: RC.sub }}>{fmtNum(cross.rsi_ma)}</td>
                        <td style={{ padding: '5px 9px' }}>
                          <Pill label={cross.kind} color={cross.direction === 'up' ? RC.green : RC.red} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <div style={{ padding: 16, fontSize: 11, color: RC.muted }}>No crosses in available history.</div>
              )}
            </Card>

            <Card title="Recent EOD bars" bodyStyle={{ padding: 0, maxHeight: 300, overflowY: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
                <thead>
                  <tr style={{ borderBottom: `1px solid ${RC.border}`, position: 'sticky', top: 0, background: RC.panel }}>
                    {['Date', 'Open', 'High', 'Low', 'Close', 'RSI', 'OI'].map(label => (
                      <th key={label} style={{ textAlign: 'left', padding: '5px 8px', fontSize: 10, fontWeight: 800, color: RC.muted, textTransform: 'uppercase', letterSpacing: 0.5 }}>{label}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {detail.recent_bars.map(bar => (
                    <tr key={bar.date} style={{ borderBottom: `1px solid ${RC.border}45` }}>
                      <td style={{ padding: '4px 8px', fontFamily: 'monospace', color: RC.text, whiteSpace: 'nowrap' }}>
                        {bar.date}
                        {bar.cross_up && <span title="Crossed up" style={{ color: RC.green, marginLeft: 4 }}>▲</span>}
                        {bar.cross_dn && <span title="Crossed down" style={{ color: RC.red, marginLeft: 4 }}>▼</span>}
                        {bar.roll && <span title={`Rolled to ${bar.contract_expiry}`} style={{ color: RC.amber, marginLeft: 4, fontSize: 9 }}>R</span>}
                      </td>
                      <td style={{ padding: '4px 8px', fontFamily: 'monospace', color: RC.sub }}>{fmtNum(bar.open)}</td>
                      <td style={{ padding: '4px 8px', fontFamily: 'monospace', color: RC.green }}>{fmtNum(bar.high)}</td>
                      <td style={{ padding: '4px 8px', fontFamily: 'monospace', color: RC.red }}>{fmtNum(bar.low)}</td>
                      <td style={{ padding: '4px 8px', fontFamily: 'monospace', color: RC.text }}>{fmtNum(bar.close)}</td>
                      <td style={{ padding: '4px 8px', fontFamily: 'monospace', color: RC.sub }}>{fmtNum(bar.rsi)}</td>
                      <td style={{ padding: '4px 8px', fontFamily: 'monospace', color: RC.muted }}>{fmtVol(bar.oi)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          </div>
        </>
      )}
    </div>
  )
}

export default RsiCrossSymbolPage
