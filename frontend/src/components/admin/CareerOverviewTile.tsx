import { useQuery } from '@tanstack/react-query'
import type { CSSProperties } from 'react'
import { fetchCareerValidatedProfiles } from '../../api/researchAdmin'

const panel: CSSProperties = {
  background: '#10141E',
  border: '1px solid #1E2332',
  borderRadius: 7,
  padding: '10px 12px',
}

const text = '#E2E8F0'
const muted = '#64748B'
const dim = '#475569'
const accent = '#22C55E'
const info = '#60A5FA'
const warn = '#F59E0B'
const line = '#1E2332'

const sectionHead: CSSProperties = {
  color: '#94A3B8',
  fontSize: 10,
  fontWeight: 700,
  letterSpacing: 1.3,
  textTransform: 'uppercase',
  marginBottom: 8,
  paddingBottom: 6,
  borderBottom: `1px solid ${line}`,
}

function formatPercent(value: number) {
  return `${(value * 100).toFixed(1)}%`
}

function pill(color: string): CSSProperties {
  return {
    border: `1px solid ${color}55`,
    background: `${color}14`,
    color,
    borderRadius: 3,
    fontSize: 8.5,
    fontWeight: 700,
    letterSpacing: 0.3,
    padding: '1px 6px',
    whiteSpace: 'nowrap',
  }
}

function Metric({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <div style={{
      background: '#0D111A', border: '1px solid #1E2332', borderRadius: 6, padding: '7px 9px',
    }}>
      <div style={{ color: muted, fontSize: 8.5, letterSpacing: 1, fontWeight: 600, textTransform: 'uppercase' }}>
        {label}
      </div>
      <div style={{ color, fontSize: 17, fontWeight: 800, marginTop: 2, lineHeight: 1.2 }}>{value}</div>
    </div>
  )
}

export function CareerOverviewTile() {
  const query = useQuery({
    queryKey: ['career-validated-summary'],
    queryFn: () => fetchCareerValidatedProfiles({ limit: 1, offset: 0 }),
    staleTime: 60_000,
  })

  if (query.isLoading) {
    return (
      <div style={panel}>
        <div style={sectionHead}>CAREER / PROFESSION VALIDATION</div>
        <div style={{ color: muted, fontSize: 11 }}>Loading career governance metrics…</div>
      </div>
    )
  }

  if (query.isError || !query.data) {
    return (
      <div style={panel}>
        <div style={sectionHead}>CAREER / PROFESSION VALIDATION</div>
        <div style={{ color: warn, fontSize: 11 }}>Career metrics are unavailable.</div>
      </div>
    )
  }

  const summary = query.data.summary
  const topIndustries = summary.top_industries.slice(0, 3)

  return (
    <div style={panel}>
      <div style={{
        display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'center',
        marginBottom: 9, paddingBottom: 6, borderBottom: `1px solid ${line}`,
      }}>
        <div style={{ ...sectionHead, marginBottom: 0, paddingBottom: 0, borderBottom: 'none' }}>
          CAREER / PROFESSION VALIDATION
        </div>
        <span style={pill(summary.synthetic_rate >= 0.8 ? warn : accent)}>
          {formatPercent(summary.synthetic_rate)} synthetic
        </span>
      </div>
      <div style={{ color: text, fontSize: 11.5, fontWeight: 700, marginBottom: 9 }}>
        Shadow synthesis across governed chart, industry, and timing signals
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 7, marginBottom: 10 }}>
        <Metric label="Profiles" value={summary.profiles_total.toLocaleString()} color={accent} />
        <Metric label="Canonical" value={summary.canonical_rows.toLocaleString()} color={info} />
        <Metric label="Synthetic" value={summary.synthetic_rows.toLocaleString()} color={warn} />
        <Metric label="Industries" value={summary.industries_covered.toLocaleString()} color={text} />
      </div>

      <div style={{ display: 'grid', gap: 5 }}>
        {topIndustries.map(item => (
          <div
            key={item.industry}
            style={{
              display: 'flex', justifyContent: 'space-between', gap: 8,
              borderBottom: `1px solid ${line}`, paddingBottom: 5,
            }}
          >
            <div style={{ color: text, fontSize: 11, fontWeight: 700 }}>{item.industry}</div>
            <div style={{ color: dim, fontSize: 10.5 }}>{item.count.toLocaleString()}</div>
          </div>
        ))}
      </div>
    </div>
  )
}
