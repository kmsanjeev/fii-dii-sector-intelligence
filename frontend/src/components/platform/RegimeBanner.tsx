import type { ReactNode } from 'react'

interface RegimeBannerProps {
  regime: string
  smartMoney: number
  fiiConviction: number
  diiConviction?: number | null
  retailScore?: number | null
  dataDate?: string | null
  right?: ReactNode
}

const REGIME_COLORS: Record<string, string> = {
  STRONG_ACCUMULATION: '#10B981',
  ACCUMULATION:        '#22C55E',
  NEUTRAL:             '#F59E0B',
  DISTRIBUTION:        '#F97316',
  STRONG_DISTRIBUTION: '#EF4444',
}

function formatDataDate(value?: string | null) {
  if (!value) return ''
  const parsed = new Date(`${value}T00:00:00`)
  if (Number.isNaN(parsed.getTime())) return value
  return parsed.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })
}

export function RegimeBanner({
  regime, smartMoney, fiiConviction, diiConviction, retailScore, dataDate, right,
}: RegimeBannerProps) {
  const color = REGIME_COLORS[regime] ?? '#64748B'
  const smSign = smartMoney >= 0 ? '+' : ''
  const retailSign = retailScore != null && retailScore >= 0 ? '+' : ''

  return (
    <div
      className="w-full border-b"
      style={{
        backgroundColor: `${color}18`,
        borderColor: `${color}40`,
        color,
        display: 'flex',
        alignItems: 'stretch',
        minHeight: 30,
        fontSize: 'clamp(11px, 2.5vw, 14px)',
      }}
    >
      <div style={{
        flex: 1, minWidth: 0,
        display: 'flex', flexWrap: 'wrap', alignItems: 'center',
        gap: 'clamp(8px, 3vw, 24px)',
        padding: 'clamp(4px, 1.5vw, 8px) clamp(10px, 3vw, 16px)',
      }}>
        <span style={{ fontWeight: 700, letterSpacing: '0.12em', whiteSpace: 'nowrap' }}>{regime}</span>
        <span style={{ whiteSpace: 'nowrap' }}>Smart Money: {smSign}{smartMoney.toFixed(1)}</span>
        <span style={{ whiteSpace: 'nowrap' }}>FII Conv: {fiiConviction.toFixed(0)}%</span>
        {diiConviction != null && (
          <span style={{ whiteSpace: 'nowrap' }}>DII Conv: {diiConviction.toFixed(0)}%</span>
        )}
        {retailScore != null && (
          <span
            style={{ whiteSpace: 'nowrap' }}
            title="Retail score — Client F&O flow score (contrarian indicator)"
          >
            Retail: {retailSign}{retailScore.toFixed(1)}
          </span>
        )}
        {dataDate && (
          <span style={{ whiteSpace: 'nowrap', opacity: 0.78 }} title="Latest participant F&O data session">
            Data: {formatDataDate(dataDate)}
          </span>
        )}
      </div>
      {right && (
        <div style={{ display: 'flex', alignItems: 'stretch', flexShrink: 0 }}>
          {right}
        </div>
      )}
    </div>
  )
}
