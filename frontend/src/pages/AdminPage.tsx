import { useState, useEffect, useCallback, type CSSProperties, type ReactNode } from 'react'
import { ResearchAdminConsole } from '../components/admin/ResearchAdminConsole'
import { EmpiricalCaseIntake } from '../components/admin/EmpiricalCaseIntake'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, fetchVedaConfiguration, getApiErrorDetail, resetVedaConfiguration, updateVedaCapabilityAccess, type CapabilityAccessState } from '../api/client'

const API = '/auth'

// ── Theme primitives (aligned with Settings hub) ──────────────────────────────

const C = {
  bg: '#0A0D14',
  card: '#10141E',
  panel: '#0D111A',
  border: '#1E2332',
  inputBorder: '#263043',
  text: '#E2E8F0',
  soft: '#CBD5E1',
  muted: '#64748B',
  dim: '#475569',
  accent: '#22C55E',
  blue: '#60A5FA',
  violet: '#A78BFA',
  amber: '#F59E0B',
  amberBright: '#FBBF24',
  red: '#EF4444',
}

const CARD: CSSProperties = {
  background: C.card,
  border: `1px solid ${C.border}`,
  borderRadius: 7,
  padding: '10px 12px',
}

const PANEL: CSSProperties = {
  background: C.panel,
  border: `1px solid ${C.border}`,
  borderRadius: 6,
  padding: '9px 10px',
}

const INPUT: CSSProperties = {
  background: C.bg,
  border: `1px solid ${C.inputBorder}`,
  borderRadius: 4,
  color: C.text,
  padding: '6px 9px',
  font: 'inherit',
  fontSize: 11,
  outline: 'none',
  boxSizing: 'border-box',
}

const SELECT: CSSProperties = {
  ...INPUT,
  colorScheme: 'dark',
  cursor: 'pointer',
}

const ITEM_LABEL: CSSProperties = {
  color: C.muted,
  fontSize: 8.5,
  letterSpacing: 1,
  fontWeight: 700,
}

const PRIMARY_BTN: CSSProperties = {
  padding: '6px 14px',
  background: C.accent,
  color: '#04120A',
  borderRadius: 4,
  border: 'none',
  cursor: 'pointer',
  fontWeight: 800,
  fontSize: 10.5,
  whiteSpace: 'nowrap',
}

const GHOST_BTN: CSSProperties = {
  border: '1px solid #1E3A5F',
  color: C.blue,
  background: 'rgba(59,130,246,.08)',
  borderRadius: 4,
  padding: '4px 10px',
  font: 'inherit',
  fontSize: 10,
  fontWeight: 700,
  cursor: 'pointer',
  whiteSpace: 'nowrap',
}

const DANGER_BTN: CSSProperties = {
  border: '1px solid #7F1D1D',
  color: '#F87171',
  background: 'rgba(239,68,68,.08)',
  borderRadius: 4,
  padding: '4px 10px',
  font: 'inherit',
  fontSize: 10,
  fontWeight: 700,
  cursor: 'pointer',
  whiteSpace: 'nowrap',
}

const SUCCESS_BTN: CSSProperties = {
  ...DANGER_BTN,
  border: '1px solid #166534',
  color: '#4ADE80',
  background: 'rgba(34,197,94,.08)',
}

function Pill({ label, color }: { label: string; color: string }) {
  return (
    <span style={{
      display: 'inline-flex', alignItems: 'center', gap: 4,
      border: `1px solid ${color}55`, background: `${color}14`, color,
      borderRadius: 3, padding: '1px 6px', fontSize: 8.5, fontWeight: 700,
      letterSpacing: 0.5, whiteSpace: 'nowrap',
    }}>
      {label}
    </span>
  )
}

function SectionTitle({ title, note, right }: { title: string; note?: string; right?: ReactNode }) {
  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap',
      marginBottom: 8, paddingBottom: 6, borderBottom: `1px solid ${C.border}`,
    }}>
      <h2 style={{ color: '#94A3B8', fontSize: 10, letterSpacing: 1.5, margin: 0 }}>{title}</h2>
      {note && <span style={{ color: C.muted, fontSize: 9 }}>{note}</span>}
      {right && <span style={{ marginLeft: 'auto' }}>{right}</span>}
    </div>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label style={{ display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0 }}>
      <span style={ITEM_LABEL}>{label}</span>
      {children}
    </label>
  )
}

// ── Types ─────────────────────────────────────────────────────────────────────

interface AuthUser { id: string; email: string; role: string; active: boolean; created_at: string }
interface ApiKey   { id: string; name: string; key_prefix: string; created_at: string; last_used_at: string | null }

// ── Users Tab ─────────────────────────────────────────────────────────────────

function UsersTab({ currentUser }: { currentUser: AuthUser | null }) {
  const [users, setUsers]         = useState<AuthUser[]>([])
  const [loading, setLoading]     = useState(true)
  const [creating, setCreating]   = useState(false)
  const [newEmail, setNewEmail]   = useState('')
  const [newPw, setNewPw]         = useState('')
  const [newRole, setNewRole]     = useState('trader')
  const [msg, setMsg]             = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const r = await api.get(`${API}/users`)
      setUsers(r.data.users || [])
    } catch (err) {
      setMsg(`Error: ${getApiErrorDetail(err, 'Error')}`)
    } finally { setLoading(false) }
  }, [])

  useEffect(() => { load() }, [load])

  const createUser = async () => {
    setMsg('')
    if (!newEmail || !newPw) { setMsg('Email and password required'); return }
    setCreating(true)
    try {
      const r = await api.post(`${API}/users`, { email: newEmail, password: newPw, role: newRole })
      const d = r.data
      setNewEmail(''); setNewPw(''); setNewRole('trader')
      setMsg(`User ${d.email} created.`)
      await load()
    } catch (err) {
      setMsg(`Error: ${getApiErrorDetail(err, 'Error')}`)
    } finally { setCreating(false) }
  }

  const toggleActive = async (u: AuthUser) => {
    try {
      await api.put(`${API}/users/${u.id}`, { active: !u.active })
      await load()
    } catch (err) {
      setMsg(`Error: ${getApiErrorDetail(err, 'Error')}`)
    }
  }

  const changeRole = async (u: AuthUser, role: string) => {
    try {
      await api.put(`${API}/users/${u.id}`, { role })
      await load()
    } catch (err) {
      setMsg(`Error: ${getApiErrorDetail(err, 'Error')}`)
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {/* Create user form */}
      <div style={CARD}>
        <SectionTitle title="CREATE USER" note="Role-based access · credentials are never displayed" />
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: 8, alignItems: 'end' }}>
          <Field label="EMAIL">
            <input
              aria-label="New user email"
              placeholder="Email"
              value={newEmail}
              onChange={e => setNewEmail(e.target.value)}
              autoComplete="off"
              style={{ ...INPUT, width: '100%' }}
            />
          </Field>
          <Field label="PASSWORD">
            <input
              aria-label="New user password"
              placeholder="Password (min 12, upper/lower/digit)"
              type="password"
              value={newPw}
              onChange={e => setNewPw(e.target.value)}
              autoComplete="new-password"
              style={{ ...INPUT, width: '100%' }}
            />
          </Field>
          <Field label="ROLE">
            <select
              aria-label="New user role"
              value={newRole}
              onChange={e => setNewRole(e.target.value)}
              style={{ ...SELECT, width: '100%' }}
            >
              <option value="trader">trader</option>
              <option value="admin">admin</option>
            </select>
          </Field>
          <button onClick={createUser} disabled={creating} style={{ ...PRIMARY_BTN, height: 29 }}>
            {creating ? '...' : 'Create'}
          </button>
        </div>
        {msg && (
          <div role="status" style={{ marginTop: 8, fontSize: 10.5, color: msg.includes('Error') || msg.includes('required') ? C.red : C.accent }}>
            {msg}
          </div>
        )}
      </div>

      {/* Users list */}
      <div style={CARD}>
        <SectionTitle
          title={`USERS (${users.length})`}
          note="Accounts allowed to sign in · deactivate or change role"
        />
        {loading ? <div style={{ color: C.muted, fontSize: 11 }}>Loading users...</div> : users.length === 0 ? (
          <div style={{ color: C.muted, fontSize: 11 }}>No users yet.</div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
              <thead>
                <tr style={{ color: C.muted, fontSize: 8.5, letterSpacing: 0.7 }}>
                  {['Email', 'Role', 'Status', 'Created', 'Actions'].map(h => (
                    <th key={h} style={{
                      textAlign: 'left', padding: '5px 7px', borderBottom: `1px solid ${C.border}`,
                      fontWeight: 600, whiteSpace: 'nowrap',
                    }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {users.map(u => (
                  <tr key={u.id} style={{ borderBottom: `1px solid ${C.border}88`, opacity: u.active ? 1 : 0.55 }}>
                    <td style={{ padding: '7px 7px', color: C.text, fontWeight: 600 }}>
                      {u.email}
                      {currentUser?.id === u.id && (
                        <span style={{ marginLeft: 6 }}><Pill label="YOU" color={C.accent} /></span>
                      )}
                    </td>
                    <td style={{ padding: '7px 7px' }}>
                      <select
                        aria-label={`Role for ${u.email}`}
                        value={u.role}
                        onChange={e => changeRole(u, e.target.value)}
                        disabled={currentUser?.id === u.id}
                        style={{
                          ...SELECT,
                          width: 96,
                          padding: '3px 6px',
                          fontSize: 10.5,
                          color: u.role === 'admin' ? C.amberBright : C.blue,
                          borderColor: u.role === 'admin' ? '#78350F' : '#1E3A5F',
                          background: u.role === 'admin' ? 'rgba(245,158,11,.08)' : 'rgba(59,130,246,.08)',
                          opacity: currentUser?.id === u.id ? 0.6 : 1,
                        }}
                      >
                        <option value="trader">trader</option>
                        <option value="admin">admin</option>
                      </select>
                    </td>
                    <td style={{ padding: '7px 7px' }}>
                      <Pill label={u.active ? 'ACTIVE' : 'INACTIVE'} color={u.active ? C.accent : C.muted} />
                    </td>
                    <td style={{ padding: '7px 7px', color: C.muted, fontSize: 10.5 }}>
                      {new Date(u.created_at).toLocaleDateString('en-IN')}
                    </td>
                    <td style={{ padding: '7px 7px' }}>
                      {currentUser?.id !== u.id && (
                        <button onClick={() => toggleActive(u)} style={u.active ? DANGER_BTN : SUCCESS_BTN}>
                          {u.active ? 'Deactivate' : 'Activate'}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

// ── API Keys Tab ──────────────────────────────────────────────────────────────

function ApiKeysTab() {
  const [keys, setKeys]       = useState<ApiKey[]>([])
  const [loading, setLoading] = useState(true)
  const [newName, setNewName] = useState('')
  const [creating, setCreating] = useState(false)
  const [newKey, setNewKey]   = useState('')
  const [msg, setMsg]         = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const r = await api.get(`${API}/api-keys`)
      setKeys(r.data.keys || [])
    } catch (err) {
      setMsg(getApiErrorDetail(err, 'Error'))
    } finally { setLoading(false) }
  }, [])

  useEffect(() => { load() }, [load])

  const create = async () => {
    if (!newName.trim()) { setMsg('Key name required'); return }
    setCreating(true); setMsg(''); setNewKey('')
    try {
      const r = await api.post(`${API}/api-keys`, { name: newName.trim() })
      const d = r.data
      setNewKey(d.key)
      setNewName('')
      await load()
    } catch (err) {
      setMsg(getApiErrorDetail(err, 'Error'))
    } finally { setCreating(false) }
  }

  const revoke = async (keyId: string) => {
    try {
      await api.delete(`${API}/api-keys/${keyId}`)
      await load()
    } catch (err) {
      setMsg(getApiErrorDetail(err, 'Error'))
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={CARD}>
        <SectionTitle title="GENERATE API KEY" note="Programmatic access · the full key is shown only once" />
        <div style={{ display: 'flex', gap: 8, alignItems: 'end', flexWrap: 'wrap' }}>
          <Field label="KEY NAME">
            <input
              aria-label="API key name"
              placeholder="Key name (e.g. my-script)"
              value={newName}
              onChange={e => setNewName(e.target.value)}
              autoComplete="off"
              style={{ ...INPUT, width: 260, maxWidth: '100%' }}
            />
          </Field>
          <button onClick={create} disabled={creating} style={{ ...PRIMARY_BTN, height: 29 }}>
            {creating ? '...' : 'Generate'}
          </button>
        </div>
        {msg && <div style={{ marginTop: 8, fontSize: 10.5, color: C.red }}>{msg}</div>}
        {newKey && (
          <div style={{
            marginTop: 10, padding: '9px 10px', borderRadius: 6,
            background: 'rgba(34,197,94,.08)', border: '1px solid #166534',
          }}>
            <div style={{ fontSize: 10.5, color: C.accent, fontWeight: 700, marginBottom: 5 }}>
              Key generated — copy it now, it will not be shown again:
            </div>
            <code style={{ fontSize: 11, color: C.text, wordBreak: 'break-all', fontFamily: 'monospace' }}>{newKey}</code>
          </div>
        )}
      </div>

      <div style={CARD}>
        <SectionTitle title={`API KEYS (${keys.length})`} note="Active keys can call the API with a bearer token" />
        {loading ? <div style={{ color: C.muted, fontSize: 11 }}>Loading keys...</div> : keys.length === 0 ? (
          <div style={{ color: C.muted, fontSize: 11 }}>No API keys yet.</div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
              <thead>
                <tr style={{ color: C.muted, fontSize: 8.5, letterSpacing: 0.7 }}>
                  {['Name', 'Prefix', 'Created', 'Last Used', ''].map(h => (
                    <th key={h} style={{
                      textAlign: 'left', padding: '5px 7px', borderBottom: `1px solid ${C.border}`,
                      fontWeight: 600, whiteSpace: 'nowrap',
                    }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {keys.map(k => (
                  <tr key={k.id} style={{ borderBottom: `1px solid ${C.border}88` }}>
                    <td style={{ padding: '7px 7px', color: C.text, fontWeight: 600 }}>{k.name}</td>
                    <td style={{ padding: '7px 7px', fontFamily: 'monospace', color: C.blue, fontSize: 10.5 }}>{k.key_prefix}...</td>
                    <td style={{ padding: '7px 7px', color: C.muted, fontSize: 10.5 }}>{new Date(k.created_at).toLocaleDateString('en-IN')}</td>
                    <td style={{ padding: '7px 7px', color: C.muted, fontSize: 10.5 }}>{k.last_used_at ? new Date(k.last_used_at).toLocaleDateString('en-IN') : 'Never'}</td>
                    <td style={{ padding: '7px 7px' }}>
                      <button onClick={() => revoke(k.id)} style={DANGER_BTN}>Revoke</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

// ── Auth Config Tab ───────────────────────────────────────────────────────────

function AuthConfigTab() {
  const [cfg, setCfg]         = useState({ enabled: false, token_expiry_days: 7 })
  const [loading, setLoading] = useState(true)
  const [saving, setSaving]   = useState(false)
  const [msg, setMsg]         = useState('')

  useEffect(() => {
    api.get(`${API}/config`)
      .then(r => { setCfg(r.data); setLoading(false) })
      .catch(err => { setMsg(getApiErrorDetail(err, 'Error')); setLoading(false) })
  }, [])

  const save = async () => {
    setSaving(true); setMsg('')
    try {
      const r = await api.put(`${API}/config`, cfg)
      setCfg(r.data); setMsg('Saved.')
    } catch (err) {
      setMsg(getApiErrorDetail(err, 'Error'))
    } finally { setSaving(false) }
  }

  if (loading) return <div style={{ color: C.muted, fontSize: 11 }}>Loading auth configuration...</div>

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10, maxWidth: 760 }}>
      <div style={{
        ...CARD, padding: '11px 12px',
        borderColor: cfg.enabled ? '#166534' : C.border,
        background: cfg.enabled ? 'rgba(34,197,94,.06)' : C.card,
      }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
              <span style={{
                width: 8, height: 8, borderRadius: '50%',
                background: cfg.enabled ? C.accent : C.amber,
                boxShadow: `0 0 0 4px ${cfg.enabled ? C.accent : C.amber}22`,
              }} />
              <div style={{ fontWeight: 800, fontSize: 12.5, color: cfg.enabled ? '#86EFAC' : C.amberBright }}>
                {cfg.enabled ? 'Authentication ENABLED' : 'Authentication DISABLED'}
              </div>
            </div>
            <div style={{ fontSize: 10.5, color: C.muted, marginTop: 5, lineHeight: 1.5 }}>
              {cfg.enabled
                ? 'All API endpoints require a valid session token.'
                : 'Platform is open for loopback-only local/dev use. Production requires explicit auth.'}
            </div>
          </div>
          <button
            onClick={() => setCfg(c => ({ ...c, enabled: !c.enabled }))}
            style={cfg.enabled ? DANGER_BTN : PRIMARY_BTN}
          >
            {cfg.enabled ? 'Disable' : 'Enable'}
          </button>
        </div>
      </div>

      <div style={CARD}>
        <SectionTitle title="SESSION POLICY" note="Token validity for signed-in sessions" />
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 10 }}>
          <div style={{ color: '#94A3B8', fontSize: 11, width: 180 }}>Session expiry (days)</div>
          <input
            aria-label="Session expiry days"
            type="number"
            style={{ ...INPUT, width: 96 }}
            value={cfg.token_expiry_days}
            onChange={e => setCfg(c => ({ ...c, token_expiry_days: parseInt(e.target.value) || 7 }))}
          />
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <button onClick={save} disabled={saving} style={PRIMARY_BTN}>
            {saving ? 'Saving...' : 'Save'}
          </button>
          {msg && (
            <span style={{ fontSize: 10.5, color: msg === 'Saved.' ? C.accent : C.red }}>{msg}</span>
          )}
        </div>
      </div>

      <div style={{ ...PANEL, color: C.muted, fontSize: 10.5, lineHeight: 1.55 }}>
        <strong style={{ color: '#94A3B8' }}>Note:</strong> Auth-disabled mode is intended only for trusted
        local/dev use. Non-loopback requests are rejected when auth is off.
      </div>
    </div>
  )
}

// ── Veda Access Tab ───────────────────────────────────────────────────────────

function VedaConfigurationTab() {
  const queryClient = useQueryClient()
  const { data, isLoading, error } = useQuery({
    queryKey: ['veda-configuration'],
    queryFn: fetchVedaConfiguration,
  })
  const update = useMutation({
    mutationFn: ({ id, state }: { id: string; state: CapabilityAccessState['admin_access_state'] }) => updateVedaCapabilityAccess(id, state),
    onSuccess: next => queryClient.setQueryData(['veda-configuration'], next),
  })
  const reset = useMutation({
    mutationFn: resetVedaConfiguration,
    onSuccess: next => queryClient.setQueryData(['veda-configuration'], next),
  })

  if (isLoading) return <div style={{ color: C.muted, fontSize: 11 }}>Loading Veda configuration...</div>
  if (error || !data) return <div style={{ color: C.red, fontSize: 11 }}>Veda configuration is unavailable. Admin authentication may be required.</div>

  const stateColor = (state: string) => state === 'ENABLED' ? C.accent : state === 'DISABLED' ? C.red : C.amber
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={CARD}>
        <SectionTitle
          title="VEDA ACCESS"
          note={`Policy ${data.policy_version} · access is configurable; maturity and safety are not`}
          right={
            <button onClick={() => reset.mutate()} disabled={reset.isPending} style={GHOST_BTN}>
              {reset.isPending ? 'Resetting...' : 'Enable all available'}
            </button>
          }
        />
        <div style={{ color: C.muted, fontSize: 10.5, marginBottom: 9, lineHeight: 1.5 }}>
          Veda conversational access — choose which capabilities are visible to users, admins only, or disabled.
        </div>
        <div style={{ display: 'grid', gap: 7 }}>
          {data.capabilities.map(cap => (
            <div
              key={cap.capability_id}
              style={{
                ...PANEL,
                display: 'grid',
                gridTemplateColumns: 'minmax(180px, 1.5fr) minmax(130px, 0.7fr) repeat(3, minmax(95px, 0.6fr))',
                gap: 10,
                alignItems: 'center',
              }}
            >
              <div>
                <div style={{ color: C.text, fontWeight: 700, fontSize: 11.5 }}>{cap.label}</div>
                <div style={{ color: C.muted, fontSize: 9.5, marginTop: 3, lineHeight: 1.45 }}>{cap.description}</div>
              </div>
              <label style={{ display: 'flex', flexDirection: 'column', gap: 3, color: C.muted, fontSize: 8.5, letterSpacing: 0.7, fontWeight: 700 }}>
                ACCESS
                <select
                  aria-label={`Access for ${cap.label}`}
                  value={cap.admin_access_state}
                  disabled={Boolean(cap.protected) || update.isPending}
                  onChange={e => update.mutate({ id: cap.capability_id, state: e.target.value as CapabilityAccessState['admin_access_state'] })}
                  style={{ ...SELECT, color: stateColor(cap.admin_access_state), padding: '3px 6px', fontSize: 10.5 }}
                >
                  <option value="ENABLED">ON</option><option value="DISABLED">OFF</option><option value="ADMIN_ONLY">ADMIN</option>
                </select>
              </label>
              <div>
                <div style={ITEM_LABEL}>RUNTIME</div>
                <div style={{ color: cap.runtime_available ? C.accent : C.amber, fontSize: 10, fontWeight: 700, marginTop: 3 }}>
                  {cap.runtime_available ? 'AVAILABLE' : 'UNAVAILABLE'}
                </div>
              </div>
              <div>
                <div style={ITEM_LABEL}>MATURITY</div>
                <div style={{ color: '#94A3B8', fontSize: 10, fontWeight: 700, marginTop: 3 }}>{cap.capability_maturity}</div>
              </div>
              <div>
                <div style={ITEM_LABEL}>EFFECTIVE</div>
                <div style={{ color: stateColor(cap.effective_access), fontSize: 10, fontWeight: 700, marginTop: 3 }}>
                  {cap.effective_access} / {cap.effective_answer_mode}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
      <div style={{
        ...PANEL, color: '#94A3B8', fontSize: 10.5, lineHeight: 1.55,
        borderColor: '#166534', background: 'rgba(34,197,94,.05)',
      }}>
        <strong style={{ color: C.accent }}>Protected safeguards: ACTIVE</strong> — safety, privacy, prompt-leak, and high-stakes boundaries cannot be disabled. Research access may be on while its external provider remains unavailable.
      </div>
    </div>
  )
}

// ── Password Tab ──────────────────────────────────────────────────────────────

function PasswordTab() {
  const [pw, setPw]         = useState('')
  const [confirm, setConfirm] = useState('')
  const [saving, setSaving] = useState(false)
  const [msg, setMsg]       = useState('')

  const save = async () => {
    setMsg('')
    if (pw.length < 12) { setMsg('Minimum 12 characters with upper/lower/digit'); return }
    if (pw !== confirm) { setMsg('Passwords do not match'); return }
    setSaving(true)
    try {
      await api.put(`${API}/me/password`, { new_password: pw })
      setPw(''); setConfirm(''); setMsg('Password updated.')
    } catch (err) {
      setMsg(getApiErrorDetail(err, 'Error'))
    } finally { setSaving(false) }
  }

  return (
    <div style={{ ...CARD, maxWidth: 520 }}>
      <SectionTitle title="CHANGE PASSWORD" note="Minimum 12 characters with upper/lower/digit" />
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div>
          <label htmlFor="admin-new-password" style={{ fontSize: 10.5, color: '#94A3B8', display: 'block', marginBottom: 4 }}>
            New Password
          </label>
          <input
            id="admin-new-password"
            type="password"
            value={pw}
            onChange={e => setPw(e.target.value)}
            style={{ ...INPUT, width: '100%', padding: '8px 10px' }}
            placeholder="min 12 characters with upper/lower/digit"
            autoComplete="new-password"
          />
        </div>
        <div>
          <label htmlFor="admin-confirm-password" style={{ fontSize: 10.5, color: '#94A3B8', display: 'block', marginBottom: 4 }}>
            Confirm Password
          </label>
          <input
            id="admin-confirm-password"
            type="password"
            value={confirm}
            onChange={e => setConfirm(e.target.value)}
            style={{ ...INPUT, width: '100%', padding: '8px 10px' }}
            autoComplete="new-password"
          />
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <button onClick={save} disabled={saving} style={PRIMARY_BTN}>
            {saving ? 'Saving...' : 'Change Password'}
          </button>
          {msg && (
            <span style={{ fontSize: 10.5, color: msg === 'Password updated.' ? C.accent : C.red }}>{msg}</span>
          )}
        </div>
      </div>
    </div>
  )
}

// ── Main Page ─────────────────────────────────────────────────────────────────

type AdminTab = 'users' | 'apikeys' | 'config' | 'veda' | 'password' | 'research' | 'empirical'

const ADMIN_SECTIONS: {
  title: string
  items: { key: AdminTab; label: string; note: string; adminOnly?: boolean }[]
}[] = [
  {
    title: 'ACCESS',
    items: [
      { key: 'users', label: 'Users', note: 'Accounts, roles & status', adminOnly: true },
      { key: 'apikeys', label: 'API Keys', note: 'Programmatic access tokens' },
      { key: 'config', label: 'Auth Config', note: 'Session & authentication policy', adminOnly: true },
      { key: 'password', label: 'My Password', note: 'Change your sign-in password' },
    ],
  },
  {
    title: 'INTELLIGENCE',
    items: [
      { key: 'veda', label: 'Veda Access', note: 'Conversational capability policy', adminOnly: true },
      { key: 'research', label: 'Research', note: 'Missions, approvals & knowledge queue', adminOnly: true },
      { key: 'empirical', label: 'Empirical Cases', note: 'Governed case intake & imports', adminOnly: true },
    ],
  },
]

export function AdminPage() {
  const storedUser = (() => {
    try { return JSON.parse(localStorage.getItem('cfip_user') || 'null') } catch { return null }
  })()

  const isAdmin = !storedUser || storedUser.role === 'admin'
  const defaultTab: AdminTab = isAdmin ? 'users' : 'apikeys'
  const [tab, setTab] = useState<AdminTab>(defaultTab)

  useEffect(() => {
    if (!isAdmin && ['users', 'config', 'veda', 'research', 'empirical'].includes(tab)) {
      setTab('apikeys')
    }
  }, [isAdmin, tab])

  const navItems = ADMIN_SECTIONS.flatMap(s => s.items).filter(t => !t.adminOnly || isAdmin)
  const activeLabel = navItems.find(t => t.key === tab)?.label ?? 'Admin Console'

  return (
    <div style={{ width: '100%', maxWidth: 1480, color: C.text, display: 'flex', flexDirection: 'column', gap: 10 }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 7, marginBottom: 3 }}>
            <Pill label="ADMIN" color={C.amberBright} />
            <Pill label={isAdmin ? 'FULL ACCESS' : 'LIMITED ACCESS'} color={isAdmin ? C.accent : C.blue} />
            <span style={{ color: C.dim, fontSize: 9 }}>Local / dev console</span>
          </div>
          <h1 style={{ color: C.text, fontSize: 18, fontWeight: 800, letterSpacing: 3, margin: 0 }}>ADMIN CONSOLE</h1>
          <div style={{ color: C.muted, fontSize: 10, marginTop: 3 }}>
            Platform administration · users, API keys, authentication policy, Veda access and research governance
          </div>
        </div>
        <a
          href="/settings"
          style={{
            marginLeft: 'auto', border: '1px solid #263043', color: '#94A3B8',
            borderRadius: 4, padding: '4px 9px', fontSize: 10, textDecoration: 'none',
            whiteSpace: 'nowrap', background: C.card,
          }}
        >
          ← Back to Settings
        </a>
      </div>

      {/* Overview strip */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: 8 }}>
        <div style={CARD}>
          <div style={ITEM_LABEL}>SIGNED IN AS</div>
          <div style={{ color: C.text, fontSize: 11.5, fontWeight: 700, marginTop: 3, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {storedUser?.email ?? 'local operator'}
          </div>
        </div>
        <div style={CARD}>
          <div style={ITEM_LABEL}>ACCESS LEVEL</div>
          <div style={{ color: isAdmin ? C.accent : C.blue, fontSize: 11.5, fontWeight: 800, marginTop: 3 }}>
            {isAdmin ? 'ADMINISTRATOR' : 'OPERATOR'}
          </div>
        </div>
        <div style={CARD}>
          <div style={ITEM_LABEL}>BROKER / API POLICY</div>
          <div style={{ color: '#93C5FD', fontSize: 11.5, fontWeight: 700, marginTop: 3 }}>
            Read-only · execution blocked
          </div>
        </div>
        <div style={CARD}>
          <div style={ITEM_LABEL}>SECRETS</div>
          <div style={{ color: C.soft, fontSize: 11.5, fontWeight: 700, marginTop: 3 }}>
            Never displayed by the API
          </div>
        </div>
      </div>

      {/* Sidebar + active pane, matching the Settings hub */}
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(195px, 225px) minmax(0, 1fr)', gap: 10, alignItems: 'start' }}>
        <aside style={{ ...CARD, padding: '8px 6px', display: 'flex', flexDirection: 'column', gap: 12 }}>
          {ADMIN_SECTIONS.map(section => {
            const items = section.items.filter(t => !t.adminOnly || isAdmin)
            if (!items.length) return null
            return (
              <div key={section.title}>
                <div style={{ color: C.dim, fontSize: 8, letterSpacing: 1, fontWeight: 700, padding: '0 8px 5px' }}>
                  {section.title}
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                  {items.map(item => {
                    const active = tab === item.key
                    return (
                      <button
                        key={item.key}
                        data-testid={`admin-tab-${item.key}`}
                        aria-current={active ? 'page' : undefined}
                        onClick={() => setTab(item.key)}
                        style={{
                          display: 'block', width: '100%', textAlign: 'left',
                          border: '1px solid ' + (active ? '#1E3A5F' : 'transparent'),
                          borderLeft: `3px solid ${active ? C.accent : 'transparent'}`,
                          background: active ? 'rgba(34,197,94,.08)' : 'transparent',
                          color: active ? C.text : '#94A3B8',
                          borderRadius: 4, padding: '6px 8px', font: 'inherit', fontSize: 10.5,
                          fontWeight: active ? 700 : 500, cursor: 'pointer',
                        }}
                      >
                        <span style={{ display: 'block', lineHeight: 1.25 }}>{item.label}</span>
                        <span style={{ display: 'block', color: active ? '#86EFAC' : C.dim, fontSize: 8.5, fontWeight: 400, marginTop: 1 }}>
                          {item.note}
                        </span>
                      </button>
                    )
                  })}
                </div>
              </div>
            )
          })}
          <div style={{ borderTop: `1px solid ${C.border}`, paddingTop: 9 }}>
            <div style={{ color: C.dim, fontSize: 8, letterSpacing: 1, fontWeight: 700, padding: '0 8px 5px' }}>
              RELATED
            </div>
            <a href="/settings" style={{ display: 'block', padding: '6px 8px', borderRadius: 4, color: C.blue, fontSize: 10, textDecoration: 'none', fontWeight: 600 }}>
              Broker Integration →
            </a>
            <a href="/data" style={{ display: 'block', padding: '6px 8px', borderRadius: 4, color: '#94A3B8', fontSize: 10, textDecoration: 'none', fontWeight: 600 }}>
              Data Control →
            </a>
          </div>
        </aside>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 9, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, color: C.dim, fontSize: 9.5, padding: '0 2px', flexWrap: 'wrap' }}>
            <span>Admin Console</span>
            <span>/</span>
            <span style={{ color: C.text, fontWeight: 700 }}>{activeLabel}</span>
            <span style={{ marginLeft: 'auto', color: C.muted }}>
              {isAdmin ? 'Full administration' : 'Operator access · API keys and password only'}
            </span>
          </div>

          {tab === 'users' && isAdmin && <UsersTab currentUser={storedUser} />}
          {tab === 'research' && isAdmin && <ResearchAdminConsole />}
          {tab === 'empirical' && isAdmin && <EmpiricalCaseIntake />}
          {tab === 'apikeys' && <ApiKeysTab />}
          {tab === 'config' && isAdmin && <AuthConfigTab />}
          {tab === 'veda' && isAdmin && <VedaConfigurationTab />}
          {tab === 'password' && <PasswordTab />}
        </div>
      </div>
    </div>
  )
}
