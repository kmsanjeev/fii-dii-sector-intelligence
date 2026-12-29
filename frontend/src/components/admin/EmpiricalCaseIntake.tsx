import { useState } from 'react'
import type { CSSProperties } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createEmpiricalCase,
  downloadEmpiricalTemplate,
  fetchEmpiricalCases,
  fetchEmpiricalImports,
  fetchEmpiricalOverview,
  ingestEmpiricalImport,
  previewEmpiricalImport,
  validateEmpiricalCase,
  type CaseIntakeForm,
} from '../../api/empiricalAdmin'

// ── Theme primitives (aligned with Admin Console / Settings) ─────────────────

const C = {
  bg: '#0A0D14',
  card: '#10141E',
  panel: '#0D111A',
  border: '#1E2332',
  inputBorder: '#263043',
  text: '#E2E8F0',
  muted: '#64748B',
  dim: '#475569',
  accent: '#22C55E',
  blue: '#60A5FA',
  amber: '#F59E0B',
  red: '#EF4444',
}

const SURFACE: CSSProperties = {
  background: C.card,
  border: `1px solid ${C.border}`,
  borderRadius: 7,
  padding: '10px 12px',
}

const PANEL: CSSProperties = {
  background: C.panel,
  border: `1px solid ${C.border}`,
  borderRadius: 6,
  padding: '8px 10px',
}

const INPUT: CSSProperties = {
  background: C.bg,
  border: `1px solid ${C.inputBorder}`,
  borderRadius: 4,
  color: C.text,
  padding: '5px 8px',
  font: 'inherit',
  fontSize: 10.5,
  outline: 'none',
  width: '100%',
  boxSizing: 'border-box',
}

const BTN: CSSProperties = {
  border: '1px solid #263043',
  color: '#94A3B8',
  background: 'transparent',
  borderRadius: 4,
  padding: '4px 10px',
  font: 'inherit',
  fontSize: 10,
  fontWeight: 700,
  cursor: 'pointer',
  whiteSpace: 'nowrap',
}

const BTN_PRIMARY: CSSProperties = {
  ...BTN,
  border: '1px solid #166534',
  color: '#4ADE80',
  background: 'rgba(34,197,94,.10)',
}

const BTN_INFO: CSSProperties = {
  ...BTN,
  border: '1px solid #1E3A5F',
  color: '#93C5FD',
  background: 'rgba(59,130,246,.10)',
}

const SECTION_HEAD: CSSProperties = {
  color: '#94A3B8',
  fontSize: 10,
  fontWeight: 700,
  letterSpacing: 1.3,
  textTransform: 'uppercase',
  marginBottom: 8,
  paddingBottom: 6,
  borderBottom: `1px solid ${C.border}`,
}

const ITEM_LABEL: CSSProperties = {
  color: C.muted,
  fontSize: 8.5,
  letterSpacing: 1,
  fontWeight: 700,
}

const fields: Array<[string, string, string?]> = [
  ['case_class', 'Case class'], ['case_family_id', 'Case family ID'], ['independent_source_family', 'Independent source family'], ['subject_name', 'Subject label'], ['subject_id', 'Subject ID'],
  ['birth_date', 'Birth date'], ['birth_time', 'Birth time'], ['birth_time_precision', 'Birth time precision'],
  ['birth_place', 'Birth place'], ['timezone', 'Timezone'], ['birth_data_source', 'Birth data source'],
  ['birth_data_quality', 'Birth data quality'], ['domain', 'Domain'], ['event_type', 'Event type'],
  ['event_start', 'Event start'], ['event_end', 'Event end'], ['event_description', 'Event description'],
  ['event_direction', 'Event direction'], ['event_verification_quality', 'Event verification'],
  ['source_type', 'Source type'], ['source_title', 'Source title'], ['source_author', 'Author'],
  ['source_publication', 'Publication'], ['source_page', 'Page'], ['source_passage_reference', 'Passage reference'],
  ['original_case_source', 'Original case source'], ['prediction_cutoff', 'Prediction cutoff'],
  ['knowledge_cutoff', 'Knowledge cutoff'], ['outcome_cutoff', 'Outcome cutoff'],
]

const fieldGroups: Array<{ title: string; keys: string[] }> = [
  { title: 'Case identity', keys: ['case_class', 'case_family_id', 'independent_source_family', 'subject_name', 'subject_id'] },
  { title: 'Birth data', keys: ['birth_date', 'birth_time', 'birth_time_precision', 'birth_place', 'timezone', 'birth_data_source', 'birth_data_quality'] },
  { title: 'Event', keys: ['domain', 'event_type', 'event_start', 'event_end', 'event_description', 'event_direction', 'event_verification_quality'] },
  { title: 'Source', keys: ['source_type', 'source_title', 'source_author', 'source_publication', 'source_page', 'source_passage_reference', 'original_case_source'] },
  { title: 'Cutoffs', keys: ['prediction_cutoff', 'knowledge_cutoff', 'outcome_cutoff'] },
]

const fieldInfo = new Map(fields.map(([key, label, placeholder]) => [key, { label, placeholder }]))
const caseClassOptions = [
  'HISTORICAL_VERIFIED', 'HISTORICAL_DOCUMENTED', 'HISTORICAL_USER_REPORTED',
  'WORKED_ASTROLOGY_CASE', 'PRACTITIONER_CASE', 'PROSPECTIVE_VERIFIED', 'PROSPECTIVE_PENDING',
]

const initialForm: CaseIntakeForm = {
  case_class: 'HISTORICAL_DOCUMENTED', birth_time_precision: 'APPROXIMATE', birth_data_quality: 'UNVERIFIED',
  domain: 'GENERAL_TIMING', event_verification_quality: 'UNVERIFIED', source_passage_reference: 'REFERENCE_NOT_VERIFIED',
}

type EmpiricalSection = 'overview' | 'single' | 'bulk' | 'imports' | 'cases'

const SECTION_TABS: Array<{ key: EmpiricalSection; label: string }> = [
  { key: 'overview', label: 'Overview' },
  { key: 'single', label: 'Single Case' },
  { key: 'bulk', label: 'Bulk Import' },
  { key: 'imports', label: 'Imports' },
  { key: 'cases', label: 'Cases' },
]

function Pill({ value }: { value: string }) {
  const color = value === 'ELIGIBLE' || value === 'VALID' || value === 'INGESTED' || value === 'ACTIVE'
    ? C.accent
    : value.includes('ERROR') || value.includes('REJECT') || value.includes('FAIL')
      ? C.red
      : C.amber
  return (
    <span style={{
      border: `1px solid ${color}55`, background: `${color}14`, color,
      borderRadius: 3, padding: '1px 6px', fontSize: 8.5, fontWeight: 700,
      letterSpacing: 0.3, whiteSpace: 'nowrap',
    }}>
      {value}
    </span>
  )
}

export function EmpiricalCaseIntake() {
  const [section, setSection] = useState<EmpiricalSection>('overview')
  const [form, setForm] = useState<CaseIntakeForm>(initialForm)
  const [validation, setValidation] = useState<any>(null)
  const [preview, setPreview] = useState<any>(null)
  const [message, setMessage] = useState('')
  const queryClient = useQueryClient()
  const overview = useQuery({ queryKey: ['empirical-overview'], queryFn: fetchEmpiricalOverview })
  const imports = useQuery({ queryKey: ['empirical-imports'], queryFn: fetchEmpiricalImports, enabled: section === 'imports' })
  const cases = useQuery({ queryKey: ['empirical-cases'], queryFn: fetchEmpiricalCases, enabled: section === 'cases' })
  const validate = useMutation({ mutationFn: validateEmpiricalCase, onSuccess: setValidation })
  const create = useMutation({
    mutationFn: createEmpiricalCase,
    onSuccess: result => {
      setMessage(`Case ${result.status}.`)
      setValidation(result.validation)
      queryClient.invalidateQueries({ queryKey: ['empirical-overview'] })
    },
    onError: error => setMessage(error instanceof Error ? error.message : 'Case could not be saved.'),
  })
  const upload = useMutation({
    mutationFn: previewEmpiricalImport,
    onSuccess: setPreview,
    onError: error => setMessage(error instanceof Error ? error.message : 'Import could not be parsed.'),
  })
  const ingest = useMutation({
    mutationFn: ingestEmpiricalImport,
    onSuccess: result => {
      setMessage(`Import ${result.status}. Accepted ${result.accepted}, rejected ${result.rejected}.`)
      queryClient.invalidateQueries({ queryKey: ['empirical-overview'] })
      queryClient.invalidateQueries({ queryKey: ['empirical-imports'] })
      queryClient.invalidateQueries({ queryKey: ['empirical-cases'] })
    },
  })

  const setField = (key: string, value: string) => setForm(current => ({ ...current, [key]: value }))
  const submitValidation = () => validate.mutate(form)
  const overviewCases = overview.data?.cases ?? 0
  const overviewEligible = overview.data?.eligible ?? 0

  return (
    <div style={{ display: 'grid', gap: 10 }}>
      {/* Header + section tabs */}
      <div style={{ ...SURFACE, padding: '10px 12px', display: 'grid', gap: 9 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap' }}>
          <div>
            <div style={{ color: C.dim, fontSize: 8.5, fontWeight: 700, letterSpacing: 1.4 }}>ADMIN / EMPIRICAL</div>
            <h2 style={{ color: C.text, fontSize: 15, fontWeight: 800, letterSpacing: 0.3, margin: '3px 0 0' }}>
              Empirical Intelligence / Case Intake
            </h2>
            <p style={{ color: C.muted, fontSize: 9.5, margin: '4px 0 0', lineHeight: 1.5 }}>
              Governed intake only. Review and validate before cases enter the shared VEDA store.
            </p>
          </div>
          <div style={{
            ...PANEL, minWidth: 150, display: 'grid',
            gridTemplateColumns: '1fr 1fr', gap: 8, alignItems: 'center',
          }}>
            <div>
              <div style={ITEM_LABEL}>REAL CASES</div>
              <div style={{ color: C.text, fontSize: 16, fontWeight: 800, marginTop: 2 }}>{overviewCases}</div>
            </div>
            <div style={{ borderLeft: `1px solid ${C.border}`, paddingLeft: 10 }}>
              <div style={{ color: C.muted, fontSize: 9.5 }}>Eligible: {overviewEligible}</div>
              <div style={{ color: overviewEligible ? C.accent : C.muted, fontSize: 10, fontWeight: 700, marginTop: 3 }}>
                {overviewEligible ? 'READY' : 'NONE YET'}
              </div>
            </div>
          </div>
        </div>

        <div style={{
          display: 'flex', gap: 2, flexWrap: 'wrap',
          borderTop: `1px solid ${C.border}`, borderBottom: `1px solid ${C.border}`, paddingTop: 5,
        }}>
          {SECTION_TABS.map(item => {
            const active = section === item.key
            return (
              <button
                key={item.key}
                onClick={() => setSection(item.key)}
                aria-current={active ? 'page' : undefined}
                style={{
                  background: 'transparent', border: 'none',
                  borderBottom: `2px solid ${active ? C.accent : 'transparent'}`,
                  color: active ? C.text : '#94A3B8',
                  padding: '5px 8px', marginBottom: -1, font: 'inherit',
                  fontSize: 10.5, fontWeight: active ? 700 : 500, cursor: 'pointer', whiteSpace: 'nowrap',
                }}
              >
                {item.label}
              </button>
            )
          })}
        </div>
      </div>

      {section === 'overview' && (
        <div style={{ ...SURFACE, display: 'grid', gap: 9 }}>
          <div style={SECTION_HEAD}>GOVERNED EMPIRICAL INTAKE</div>
          <div style={{ color: C.text, fontSize: 12, fontWeight: 700 }}>Ready for governed empirical input</div>
          <div style={{ color: '#94A3B8', fontSize: 11 }}>
            {overviewCases === 0
              ? 'No empirical cases have been added yet.'
              : `${overviewCases} case${overviewCases === 1 ? '' : 's'} in the governed store · ${overviewEligible} eligible for downstream use.`}
          </div>
          <div style={{ display: 'flex', gap: 7, flexWrap: 'wrap', paddingTop: 2 }}>
            <button style={BTN_PRIMARY} onClick={() => setSection('single')}>Add Case</button>
            <button style={BTN_INFO} onClick={() => setSection('bulk')}>Import CSV/XLSX</button>
            <button style={BTN} onClick={() => downloadEmpiricalTemplate('csv')}>Download CSV template</button>
            <button style={BTN} onClick={() => downloadEmpiricalTemplate('xlsx')}>Download XLSX template</button>
          </div>
        </div>
      )}

      {section === 'single' && (
        <div style={{ display: 'grid', gap: 10 }}>
          <div style={SURFACE}>
            <div style={SECTION_HEAD}>SINGLE CASE INTAKE</div>
            <div style={{ display: 'grid', gap: 11 }}>
              {fieldGroups.map(group => (
                <div key={group.title}>
                  <div style={{
                    color: C.muted, fontSize: 8.5, fontWeight: 700, letterSpacing: 1,
                    textTransform: 'uppercase', marginBottom: 6,
                  }}>
                    {group.title}
                  </div>
                  <div style={{
                    display: 'grid',
                    gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))',
                    gap: 8,
                  }}>
                    {group.keys.map(key => {
                      const info = fieldInfo.get(key)
                      if (!info) return null
                      const placeholder = info.placeholder ?? (key.includes('date') || key.includes('cutoff') || key.includes('start') || key.includes('end') ? 'YYYY-MM-DD' : '')
                      return (
                        <label
                          key={key}
                          style={{ display: 'grid', gap: 4, color: '#94A3B8', fontSize: 10, minWidth: 0 }}
                        >
                          <span>{info.label}</span>
                          {key === 'case_class' ? (
                            <select
                              value={String(form[key] ?? '')}
                              onChange={event => setField(key, event.target.value)}
                              style={INPUT}
                            >
                              {caseClassOptions.map(item => <option key={item}>{item}</option>)}
                            </select>
                          ) : (
                            <input
                              value={String(form[key] ?? '')}
                              onChange={event => setField(key, event.target.value)}
                              style={INPUT}
                              placeholder={placeholder}
                            />
                          )}
                        </label>
                      )
                    })}
                  </div>
                </div>
              ))}
            </div>
            <div style={{ display: 'flex', gap: 7, marginTop: 12, flexWrap: 'wrap', alignItems: 'center' }}>
              <button style={BTN_INFO} onClick={submitValidation} disabled={validate.isPending}>Validate</button>
              <button
                style={BTN_PRIMARY}
                onClick={() => create.mutate(form)}
                disabled={create.isPending || !validation || validation.status === 'ERROR'}
              >
                Save Case
              </button>
              {create.isPending && <span style={{ color: C.muted, fontSize: 10 }}>Saving…</span>}
            </div>
            {validation && (
              <div style={{ ...PANEL, marginTop: 10, display: 'grid', gap: 6 }}>
                <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center', fontSize: 10.5, color: '#94A3B8' }}>
                  <span>Status: <Pill value={validation.status} /></span>
                  <span>Eligibility: <Pill value={validation.eligibility} /></span>
                  <span>Quality: <Pill value={validation.quality} /></span>
                </div>
                {[...(validation.errors ?? []), ...(validation.warnings ?? [])].map((item: any) => (
                  <div
                    key={`${item.code}-${item.field}`}
                    style={{ color: item.code.includes('ERROR') ? C.red : C.amber, fontSize: 10.5 }}
                  >
                    {item.code}: {item.message}
                  </div>
                ))}
              </div>
            )}
            {message && (
              <p style={{
                color: /could not|cannot|failed/i.test(message) ? C.red : C.accent,
                fontSize: 10.5, margin: '10px 0 0',
              }}>
                {message}
              </p>
            )}
          </div>
        </div>
      )}

      {section === 'bulk' && (
        <div style={{ display: 'grid', gap: 10 }}>
          <div style={SURFACE}>
            <div style={SECTION_HEAD}>UPLOAD CSV OR XLSX</div>
            <div style={{ color: C.muted, fontSize: 10.5, marginBottom: 8, lineHeight: 1.5 }}>
              Upload is parsed and staged. Nothing is ingested until explicit approval.
            </div>
            <input
              type="file"
              accept=".csv,.xlsx"
              onChange={event => {
                const file = event.target.files?.[0]
                if (file) upload.mutate(file)
              }}
              style={{ ...INPUT, width: 'auto', maxWidth: '100%' }}
            />
          </div>

          {preview && (
            <div style={SURFACE}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'flex-start', marginBottom: 10 }}>
                <div>
                  <div style={{ color: C.text, fontSize: 12, fontWeight: 700 }}>{preview.filename}</div>
                  <div style={{ color: C.muted, fontSize: 10, marginTop: 2 }}>
                    Import {preview.import_id} / {preview.file_type}
                  </div>
                </div>
                <button
                  style={BTN_PRIMARY}
                  disabled={ingest.isPending || preview.summary.errors > 0}
                  onClick={() => ingest.mutate(preview.import_id)}
                >
                  Approve valid rows
                </button>
              </div>
              <div style={{
                display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(105px, 1fr))',
                gap: 7, marginBottom: 10,
              }}>
                {([
                  ['Rows', preview.summary.rows],
                  ['Valid', preview.summary.valid],
                  ['Warnings', preview.summary.warnings],
                  ['Errors', preview.summary.errors],
                  ['Duplicates', preview.summary.duplicates],
                  ['Eligible', preview.summary.eligible],
                ] as [string, number][]).map(([label, value]) => (
                  <div key={label} style={{ ...PANEL, padding: '6px 8px' }}>
                    <div style={{ ...ITEM_LABEL, textTransform: 'uppercase' }}>{label}</div>
                    <div style={{
                      color: label === 'Errors' && value > 0 ? C.red : label === 'Eligible' ? C.accent : C.text,
                      fontSize: 13, fontWeight: 700, marginTop: 2,
                    }}>
                      {value}
                    </div>
                  </div>
                ))}
              </div>
              <div style={{ overflowX: 'auto' }}>
                <table className="cf-table" style={{ width: '100%' }}>
                  <thead>
                    <tr><th>Row</th><th>Status</th><th>Eligibility</th><th>Duplicate</th><th>Issues</th></tr>
                  </thead>
                  <tbody>
                    {preview.rows.map((row: any) => (
                      <tr key={row.row_number}>
                        <td>{row.row_number}</td>
                        <td><Pill value={row.status} /></td>
                        <td>{row.validation.eligibility}</td>
                        <td>{row.validation.duplicate_state}</td>
                        <td>{row.validation.errors.concat(row.validation.warnings).map((item: any) => item.code).join(', ') || 'None'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {section === 'imports' && (
        <div style={SURFACE}>
          <div style={SECTION_HEAD}>IMPORT HISTORY</div>
          <div style={{ overflowX: 'auto' }}>
            <table className="cf-table" style={{ width: '100%' }}>
              <thead>
                <tr><th>Import</th><th>File</th><th>Rows</th><th>Status</th><th>Uploaded</th></tr>
              </thead>
              <tbody>
                {(imports.data?.imports ?? []).map((item: any) => (
                  <tr key={item.import_id}>
                    <td>{item.import_id}</td>
                    <td>{item.filename}</td>
                    <td>{item.row_count}</td>
                    <td><Pill value={item.status} /></td>
                    <td>{item.uploaded_at}</td>
                  </tr>
                ))}
                {(imports.data?.imports ?? []).length === 0 && (
                  <tr><td colSpan={5} style={{ color: C.muted, padding: 10 }}>No imports yet.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {section === 'cases' && (
        <div style={SURFACE}>
          <div style={SECTION_HEAD}>CASES</div>
          <div style={{ overflowX: 'auto' }}>
            <table className="cf-table" style={{ width: '100%' }}>
              <thead>
                <tr><th>Case ID</th><th>Subject</th><th>Class</th><th>Domain</th><th>Quality</th><th>Leakage</th></tr>
              </thead>
              <tbody>
                {(cases.data?.cases ?? []).map((item: any) => (
                  <tr key={item.case_id}>
                    <td>{item.case_id}</td>
                    <td>{item.subject_id}</td>
                    <td>{item.case_class}</td>
                    <td>{item.domain}</td>
                    <td>{item.quality}</td>
                    <td>{item.leakage_status}</td>
                  </tr>
                ))}
                {(cases.data?.cases ?? []).length === 0 && (
                  <tr><td colSpan={6} style={{ color: C.muted, padding: 10 }}>No cases yet.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
