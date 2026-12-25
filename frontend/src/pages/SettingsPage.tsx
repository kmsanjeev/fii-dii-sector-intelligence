import { useState, type ReactNode } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, fetchHealth, getApiErrorDetail } from '../api/client'

// ── Types ────────────────────────────────────────────────────────────────────

type HealthInfo = {
  status?: string
  datasets_loaded?: number
  datasets_total?: number
}

type AuthMe = {
  enabled: boolean
  user: { id?: number | string; email?: string; role?: string } | null
}

type BrokerStatus = {
  connected:           boolean
  broker:              string | null
  client_id:           string | null
  credentials_set_at:  string | null
  holdings_count:      number
  last_synced:         string | null
}

type ProviderManifest = {
  provider_id:        string
  display_name:       string
  provider_type:      string
  source_authority?:  string
  licensing_state:    string
  capabilities:       string[]
  limitations:        string[]
  auth_modes?:        string[]
  account_required?:  boolean
  live_support?:      boolean
  historical_support?: boolean
  portfolio_support?: boolean
  execution_support?: boolean
  health_probe?:      string
  documentation_url?: string
}

type ProviderConnection = {
  connection_id:        string
  provider_id:          string
  connection_state:     string
  auth_state?:          string
  health?:              string
  entitlement_state?:   string
  last_failure?:        string | null
}

type BrokerProvidersResponse = {
  providers:   ProviderManifest[]
  connections: ProviderConnection[]
  execution?:  { enabled: boolean; reason: string }
}

type Resolution = {
  capability:          string
  selected_provider:   string | null
  provider_type?:      string | null
  reason:              string
  source_authority?:   string | null
  fallback_used?:      boolean
  freshness_expectation?: string
  limitations?:        string[]
  alternatives?:       string[]
}

type ChatProvider = {
  priority:    number
  name:        string
  model:       string
  env_var:     string
  configured:  boolean
  base_url:    string
  auth?:       string
}

type ChatProvidersResponse = {
  providers:        ChatProvider[]
  configured_count: number
  total_count:      number
  primary:          string | null
  error?:           string
}

type ChatCapabilities = {
  research_enabled?:            boolean
  research_provider_available?: boolean
  research_runtime_ready?:      boolean
  default_research_provider?:   string
  attachments_enabled?:         boolean
  voice_enabled?:               boolean
  mcp_enabled?:                 boolean
  mcp_server_names?:            string[]
  policy_version?:              string
}

type PipelineStatus = {
  state:        string
  last_run_at?: string | null
  next_run_ist?: string | null
}

// ── API ──────────────────────────────────────────────────────────────────────

const fetchBrokerStatus = (): Promise<BrokerStatus> =>
  api.get<BrokerStatus>('/broker/status').then(r => r.data)
const fetchBrokerProviders = (): Promise<BrokerProvidersResponse> =>
  api.get<BrokerProvidersResponse>('/broker/providers').then(r => r.data)
const fetchChatProviders = (): Promise<ChatProvidersResponse> =>
  api.get<ChatProvidersResponse>('/chat/providers').then(r => r.data)
const fetchAuthMe = (): Promise<AuthMe> =>
  api.get<AuthMe>('/auth/me').then(r => r.data)
const fetchChatCapabilities = (): Promise<ChatCapabilities> =>
  api.get<ChatCapabilities>('/chat/capabilities').then(r => r.data)
const fetchPipelineStatus = (): Promise<PipelineStatus> =>
  api.get<PipelineStatus>('/pipeline/status').then(r => r.data)

async function saveAuth(broker: string, client_id: string, access_token: string) {
  try {
    return (await api.post('/broker/auth', { broker, client_id, access_token })).data as { valid?: boolean }
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Auth save failed'))
  }
}

async function clearAuth() {
  return (await api.delete('/broker/auth')).data
}

async function resolveCapability(capability: string): Promise<Resolution> {
  try {
    return (await api.post<Resolution>('/broker/providers/resolve', { capability })).data
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Capability resolution failed'))
  }
}

// ── Shared style constants & primitives ──────────────────────────────────────

const CARD: React.CSSProperties = {
  background: '#141720', border: '1px solid #1E2332', borderRadius: 6, padding: 20,
}
const inp: React.CSSProperties = {
  background: '#0A0D14', border: '1px solid #1E2332', borderRadius: 4,
  color: '#E2E8F0', padding: '6px 10px', fontSize: 11, outline: 'none', width: '100%',
}

function Row({ label, value, valueColor, mono = false }: {
  label: string
  value: ReactNode
  valueColor?: string
  mono?: boolean
}) {
  return (
    <div className="flex justify-between items-center" style={{ gap: 12 }}>
      <span style={{ color: '#64748B', fontSize: 12, flexShrink: 0 }}>{label}</span>
      <span style={{
        color: valueColor ?? '#94A3B8', fontSize: 12, textAlign: 'right',
        fontFamily: mono ? 'monospace' : undefined, wordBreak: 'break-word',
      }}>{value}</span>
    </div>
  )
}

function SectionHead({ title, note }: { title: string; note?: string }) {
  return (
    <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, marginBottom: 12 }}>
      <h2 style={{ color: '#64748B', fontSize: 10, letterSpacing: 2, margin: 0 }}>{title}</h2>
      {note && <span style={{ color: '#475569', fontSize: 9 }}>{note}</span>}
    </div>
  )
}

function StatusDot({ ok }: { ok: boolean }) {
  return (
    <span style={{
      display: 'inline-block', width: 7, height: 7, borderRadius: '50%',
      background: ok ? '#22C55E' : '#475569', marginRight: 6, flexShrink: 0,
    }} />
  )
}

function Badge({ label, color }: { label: string; color: string }) {
  return (
    <span style={{
      display: 'inline-block', padding: '1px 7px', borderRadius: 3,
      fontSize: 9, fontWeight: 700, letterSpacing: 0.4, whiteSpace: 'nowrap',
      color, border: `1px solid ${color}55`, background: `${color}14`,
    }}>{label}</span>
  )
}

function FieldLabel({ children }: { children: ReactNode }) {
  return <div style={{ color: '#64748B', fontSize: 10, marginBottom: 4 }}>{children}</div>
}

function Btn({ onClick, children, disabled = false, color = '#22C55E', type = 'button' }: {
  onClick?: () => void; children: ReactNode; disabled?: boolean; color?: string; type?: 'button' | 'submit'
}) {
  return (
    <button type={type} onClick={onClick} disabled={disabled} style={{
      padding: '6px 16px', borderRadius: 4, fontSize: 11, fontWeight: 700,
      border: `1px solid ${color}`, background: 'transparent',
      color: disabled ? '#334155' : color,
      cursor: disabled ? 'not-allowed' : 'pointer',
      borderColor: disabled ? '#334155' : color,
    }}>
      {children}
    </button>
  )
}

function hostOf(url?: string): string {
  if (!url) return ''
  try { return new URL(url).host } catch { return url }
}

// ── Dhan connection form ─────────────────────────────────────────────────────

function DhanForm({ status }: { status: BrokerStatus }) {
  const qc = useQueryClient()
  const [clientId,    setClientId]    = useState('')
  const [accessToken, setAccessToken] = useState('')
  const [showForm,    setShowForm]    = useState(!status.connected)
  const [msg,         setMsg]         = useState('')

  const authMut = useMutation({
    mutationFn: () => saveAuth('dhan', clientId, accessToken),
    onSuccess: d => {
      setMsg(d.valid ? 'Connected successfully.' : 'Saved -- Dhan ping failed. Check credentials.')
      setShowForm(false)
      setClientId('')
      setAccessToken('')
      qc.invalidateQueries({ queryKey: ['broker-status'] })
      qc.invalidateQueries({ queryKey: ['provider-manifests'] })
    },
    onError: (e: Error) => setMsg(e.message),
  })

  const clearMut = useMutation({
    mutationFn: clearAuth,
    onSuccess: () => {
      setShowForm(true)
      setMsg('')
      qc.invalidateQueries({ queryKey: ['broker-status'] })
      qc.invalidateQueries({ queryKey: ['provider-manifests'] })
    },
    onError: (e: Error) => setMsg(e.message),
  })

  return (
    <div>
      {status.connected && (
        <div style={{ display: 'flex', gap: 20, marginBottom: 14, flexWrap: 'wrap' }}>
          <div>
            <div style={{ color: '#64748B', fontSize: 9, letterSpacing: 1 }}>CLIENT ID</div>
            <div style={{ color: '#E2E8F0', fontSize: 12, fontWeight: 600, marginTop: 2 }}>{status.client_id}</div>
          </div>
          <div>
            <div style={{ color: '#64748B', fontSize: 9, letterSpacing: 1 }}>HOLDINGS</div>
            <div style={{ color: '#E2E8F0', fontSize: 12, fontWeight: 600, marginTop: 2 }}>{status.holdings_count}</div>
          </div>
          <div>
            <div style={{ color: '#64748B', fontSize: 9, letterSpacing: 1 }}>CREDENTIALS SET</div>
            <div style={{ color: '#94A3B8', fontSize: 12, marginTop: 2 }}>
              {status.credentials_set_at?.slice(0, 16) ?? '--'}
            </div>
          </div>
          {status.last_synced && (
            <div>
              <div style={{ color: '#64748B', fontSize: 9, letterSpacing: 1 }}>LAST SYNCED</div>
              <div style={{ color: '#94A3B8', fontSize: 12, marginTop: 2 }}>{status.last_synced}</div>
            </div>
          )}
        </div>
      )}

      {showForm && (
        <div>
          <div style={{ color: '#64748B', fontSize: 10, marginBottom: 12, lineHeight: 1.5 }}>
            Client ID = Dhan User ID. Access token: Dhan app &gt; My Profile &gt; Generate Access Token
            (valid 30 days). Credentials are stored locally in encrypted form; reconnect if the local
            credential key is intentionally removed.
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 12 }}>
            <div style={{ flex: 1, minWidth: 140 }}>
              <FieldLabel>Client ID (Dhan User ID)</FieldLabel>
              <input value={clientId} onChange={e => setClientId(e.target.value)}
                placeholder="e.g. 1100123456" style={inp} aria-label="Dhan client ID" />
            </div>
            <div style={{ flex: 2, minWidth: 220 }}>
              <FieldLabel>Access Token</FieldLabel>
              <input type="password" value={accessToken} onChange={e => setAccessToken(e.target.value)}
                placeholder="Paste Dhan access token" style={inp} aria-label="Dhan access token" />
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <Btn onClick={() => authMut.mutate()} disabled={!clientId || !accessToken || authMut.isPending}>
              {authMut.isPending ? 'Connecting...' : 'Connect Dhan'}
            </Btn>
            {status.connected && (
              <Btn onClick={() => setShowForm(false)} color="#64748B">Cancel</Btn>
            )}
          </div>
        </div>
      )}

      {!showForm && status.connected && (
        <div style={{ display: 'flex', gap: 8 }}>
          <Btn onClick={() => setShowForm(true)} color="#64748B">Update Token</Btn>
          <Btn onClick={() => clearMut.mutate()} color="#EF4444" disabled={clearMut.isPending}>
            {clearMut.isPending ? 'Disconnecting...' : 'Disconnect'}
          </Btn>
        </div>
      )}

      {msg && (
        <div style={{
          color: msg.toLowerCase().includes('success') || msg.toLowerCase().includes('connected') ? '#22C55E' : '#F59E0B',
          fontSize: 11, marginTop: 10,
        }}>
          {msg}
        </div>
      )}
    </div>
  )
}

// ── Broker & provider cards ──────────────────────────────────────────────────

function BrokerCard({
  name, logo, status, badge, children, defaultOpen = false, expandable = true,
}: {
  name: string
  logo: string
  status?: 'CONNECTED' | 'DISCONNECTED'
  badge?: ReactNode
  children?: ReactNode
  defaultOpen?: boolean
  expandable?: boolean
}) {
  const [expanded, setExpanded] = useState(defaultOpen)
  const isConnected = status === 'CONNECTED'
  const open = expandable && expanded && !!children

  return (
    <div style={{
      background: '#0A0D14', border: '1px solid #1E2332', borderRadius: 6, overflow: 'hidden',
      borderColor: isConnected ? '#22C55E44' : '#1E2332',
    }}>
      <div
        style={{
          display: 'flex', alignItems: 'center', padding: '12px 16px', gap: 12,
          cursor: expandable && children ? 'pointer' : 'default',
        }}
        onClick={() => expandable && children && setExpanded(v => !v)}
      >
        <span style={{ fontSize: 20, width: 28, textAlign: 'center' }}>{logo}</span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ color: '#E2E8F0', fontWeight: 700, fontSize: 13 }}>{name}</div>
          {badge && <div style={{ marginTop: 3 }}>{badge}</div>}
        </div>
        {status && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <StatusDot ok={isConnected} />
            <span style={{ color: isConnected ? '#22C55E' : '#475569', fontSize: 11, fontWeight: 700 }}>
              {status}
            </span>
          </div>
        )}
        {expandable && children && (
          <span style={{ color: '#475569', fontSize: 14 }}>{expanded ? '−' : '+'}</span>
        )}
      </div>

      {open && (
        <div style={{ padding: '0 16px 16px 16px', borderTop: '1px solid #1E2332' }}>
          <div style={{ height: 14 }} />
          {children}
        </div>
      )}
    </div>
  )
}

function providerStatusLabel(provider: ProviderManifest, brokerStatus: BrokerStatus | undefined, connections: ProviderConnection[]): {
  label: string; color: string; detail: string
} {
  const connection = connections.find(c => c.provider_id === provider.provider_id)
  const connected =
    (provider.provider_id === brokerStatus?.broker && !!brokerStatus?.connected) ||
    connection?.connection_state === 'CONNECTED'
  if (connected) {
    const detail = [connection?.health, connection?.entitlement_state]
      .filter(v => v && v !== 'UNKNOWN')
      .join(' · ')
    return {
      label: 'CONNECTED',
      color: '#22C55E',
      detail: detail || 'broker credentials saved',
    }
  }
  if (provider.provider_id === 'local-governed') {
    return { label: 'AVAILABLE', color: '#22C55E', detail: 'local governed stores' }
  }
  if (provider.provider_id === 'csv-import') {
    return { label: 'AVAILABLE', color: '#22C55E', detail: 'file upload, no credentials' }
  }
  if (connection?.connection_state) {
    return {
      label: connection.connection_state,
      color: '#F59E0B',
      detail: [connection.health, connection.entitlement_state].filter(Boolean).join(' · ') || 'no active connection',
    }
  }
  if (provider.provider_type === 'RESEARCH_CANDIDATE') {
    return { label: 'RESEARCH ONLY', color: '#64748B', detail: 'not a production live authority' }
  }
  if (provider.provider_type === 'PUBLIC_COMPATIBILITY') {
    return { label: 'COMPATIBILITY', color: '#64748B', detail: 'public compatibility only' }
  }
  if (provider.licensing_state === 'POLICY_REVIEW_REQUIRED') {
    return { label: 'POLICY REVIEW', color: '#F59E0B', detail: 'official portal scope not validated' }
  }
  return { label: 'NOT CONFIGURED', color: '#64748B', detail: provider.limitations?.[0] ?? 'no connection configured' }
}

// ── Main Page ────────────────────────────────────────────────────────────────

export function SettingsPage() {
  const { data: health, isLoading: healthLoading, isError: healthError } = useQuery<HealthInfo>({
    queryKey: ['health'], queryFn: fetchHealth, refetchInterval: 60000, retry: false,
  })
  const { data: authMe } = useQuery<AuthMe>({
    queryKey: ['auth-me-settings'], queryFn: fetchAuthMe, refetchInterval: 60000, retry: false,
  })
  const { data: brokerStatus } = useQuery<BrokerStatus>({
    queryKey: ['broker-status'], queryFn: fetchBrokerStatus, refetchInterval: 30000, retry: false,
  })
  const { data: providerData, isError: providerError } = useQuery<BrokerProvidersResponse>({
    queryKey: ['provider-manifests'], queryFn: fetchBrokerProviders, refetchInterval: 60000, retry: false,
  })
  const { data: chatProviders, isLoading: chatProvidersLoading, isError: chatProvidersError } = useQuery<ChatProvidersResponse>({
    queryKey: ['chat-providers'], queryFn: fetchChatProviders, refetchInterval: 60000, retry: false,
  })
  const { data: chatCaps, isError: chatCapsError } = useQuery<ChatCapabilities>({
    queryKey: ['chat-capabilities-settings'], queryFn: fetchChatCapabilities, refetchInterval: 60000, retry: false,
  })
  const { data: pipeline } = useQuery<PipelineStatus>({
    queryKey: ['pipeline-status-settings'], queryFn: fetchPipelineStatus, refetchInterval: 60000, retry: false,
  })

  const [capability, setCapability] = useState('LIVE_LTP')
  const resolveMutation = useMutation({ mutationFn: () => resolveCapability(capability) })

  const manifests = providerData?.providers ?? []
  const connections = providerData?.connections ?? []
  const brokerManifests = manifests.filter(p => p.provider_type === 'BROKER')
  const dhanConnected = !!brokerStatus?.connected && brokerStatus.broker === 'dhan'

  const capabilityOptions = Array.from(new Set([
    ...manifests.flatMap(p => p.capabilities ?? []),
    'ORDER_EXECUTE',
  ])).sort()

  const aiHealthLabel = healthError ? 'OFFLINE' : health?.status === 'ok' ? 'ONLINE' : healthLoading ? 'CHECKING' : 'UNKNOWN'
  const aiHealthColor = healthError ? '#EF4444' : health?.status === 'ok' ? '#22C55E' : '#64748B'

  const authLabel = !authMe
    ? 'CHECKING'
    : authMe.enabled
      ? (authMe.user ? `${authMe.user.email ?? 'signed in'}${authMe.user.role ? ` · ${authMe.user.role}` : ''}` : 'ENABLED — not signed in')
      : 'DISABLED (local/dev)'
  const authColor = !authMe ? '#64748B' : authMe.enabled ? '#22C55E' : '#F59E0B'

  return (
    <div style={{ maxWidth: 960, display: 'flex', flexDirection: 'column', gap: 28 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12 }}>
        <h1 style={{ color: '#E2E8F0', fontSize: 16, fontWeight: 700, letterSpacing: 3, margin: 0 }}>
          SETTINGS
        </h1>
        <span style={{ color: '#475569', fontSize: 10 }}>
          Live platform, provider and broker configuration · secrets are never displayed
        </span>
      </div>

      {/* ── Platform & Session ─────────────────────────────────────────── */}
      <section>
        <SectionHead title="PLATFORM & SESSION" />
        <div style={{ ...CARD, display: 'flex', flexDirection: 'column', gap: 10 }}>
          <Row
            label="API Status"
            value={aiHealthLabel}
            valueColor={aiHealthColor}
          />
          <Row
            label="Datasets Loaded"
            value={healthLoading ? 'Loading...' : `${health?.datasets_loaded ?? 0} / ${health?.datasets_total ?? 0}`}
          />
          <Row label="Authentication" value={authLabel} valueColor={authColor} />
          <Row label="API Transport" value="/api (axios client, Bearer token when auth enabled)" />
          <Row
            label="Data Pipeline"
            value={pipeline ? `${pipeline.state}${pipeline.last_run_at ? ` · last ${pipeline.last_run_at}` : ''}${pipeline.next_run_ist ? ` · next ${pipeline.next_run_ist}` : ''}` : 'Unavailable'}
          />
          <Row
            label="Alert Delivery"
            value="Environment-managed (TELEGRAM_BOT_TOKEN); runs via the daily alert stage"
          />
        </div>
      </section>

      {/* ── Broker Connections ────────────────────────────────────────── */}
      <section>
        <SectionHead
          title="BROKER CONNECTIONS"
          note="Live read-only sync · ORDER_EXECUTE is prohibited by platform policy"
        />
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {brokerStatus && (
            <BrokerCard
              name="Dhan"
              logo="D"
              status={dhanConnected ? 'CONNECTED' : 'DISCONNECTED'}
              defaultOpen={!dhanConnected}
            >
              {brokerStatus && <DhanForm status={brokerStatus} />}
            </BrokerCard>
          )}
          {brokerManifests.filter(p => p.provider_id !== 'dhan').map(provider => (
            <BrokerCard
              key={provider.provider_id}
              name={provider.display_name}
              logo={provider.display_name.slice(0, 1).toUpperCase()}
              badge={(
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                  <Badge label="MANIFEST ONLY" color="#64748B" />
                  <span style={{ color: '#475569', fontSize: 10 }}>
                    {provider.licensing_state.toLowerCase().replace(/_/g, ' ')}
                    {provider.capabilities.length > 0
                      ? ` · ${provider.capabilities.length} documented capabilities (unvalidated)`
                      : ' · no market capabilities advertised'}
                  </span>
                </div>
              )}
              expandable={!!provider.limitations?.length || !!provider.documentation_url}
            >
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <Row label="Provider ID" value={provider.provider_id} mono />
                <Row label="Source Authority" value={provider.source_authority ?? '—'} />
                <Row
                  label="Auth Modes"
                  value={(provider.auth_modes ?? []).join(', ') || '—'}
                  mono
                />
                <Row
                  label="Capabilities"
                  value={provider.capabilities.length > 0 ? provider.capabilities.join(', ') : 'none advertised'}
                />
                {(provider.limitations ?? []).map((limitation, index) => (
                  <div key={index} style={{ color: '#F59E0B', fontSize: 10, lineHeight: 1.4 }}>
                    {limitation}
                  </div>
                ))}
                {provider.documentation_url && (
                  <a href={provider.documentation_url} target="_blank" rel="noreferrer"
                    style={{ color: '#60A5FA', fontSize: 10 }}>
                    Official documentation
                  </a>
                )}
              </div>
            </BrokerCard>
          ))}
          <div style={{ ...CARD, padding: '12px 16px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 6 }}>
              <span style={{ fontSize: 18 }}>F</span>
              <div style={{ color: '#E2E8F0', fontWeight: 700, fontSize: 13 }}>CSV / File Import</div>
              <div style={{ marginLeft: 'auto' }}>
                <Badge label="ALWAYS ON" color="#22C55E" />
              </div>
            </div>
            <div style={{ color: '#64748B', fontSize: 11 }}>
              No broker API? Import holdings and trades CSV files from any broker export on the&nbsp;
              <a href="/broker" style={{ color: '#3B82F6' }}>Broker page</a>.
              {manifests.some(p => p.provider_id === 'csv-import')
                ? ' CSV import is registered in the provider fabric.'
                : ' Supported via platform file import.'}
            </div>
          </div>
        </div>
      </section>

      {/* ── Market Data Provider Fabric ──────────────────────────────── */}
      <section>
        <SectionHead
          title="MARKET DATA PROVIDER FABRIC"
          note="Capability-gated, read-only metadata · no provider secrets shown"
        />
        <div style={{ ...CARD, display: 'flex', flexDirection: 'column', gap: 10 }}>
          {providerError ? (
            <div style={{ color: '#EF4444', fontSize: 11 }}>Provider fabric unavailable.</div>
          ) : manifests.length === 0 ? (
            <div style={{ color: '#64748B', fontSize: 11 }}>No provider manifests available.</div>
          ) : (
            <>
              <div style={{ color: '#64748B', fontSize: 10, lineHeight: 1.5 }}>
                {manifests.length} providers · {connections.length} active connections · execution{' '}
                <span style={{ color: '#F59E0B' }}>
                  {providerData?.execution?.enabled ? 'ENABLED' : 'DISABLED'}
                </span>
                {providerData?.execution?.reason ? ` (${providerData.execution.reason})` : ''}
              </div>

              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
                  <thead>
                    <tr style={{ color: '#475569', borderBottom: '1px solid #1E2332' }}>
                      <th style={{ textAlign: 'left', padding: '5px 6px' }}>Provider</th>
                      <th style={{ textAlign: 'left', padding: '5px 6px' }}>Type</th>
                      <th style={{ textAlign: 'left', padding: '5px 6px' }}>Licensing</th>
                      <th style={{ textAlign: 'left', padding: '5px 6px' }}>State</th>
                      <th style={{ textAlign: 'right', padding: '5px 6px' }}>Capabilities</th>
                    </tr>
                  </thead>
                  <tbody>
                    {manifests.map(provider => {
                      const st = providerStatusLabel(provider, brokerStatus, connections)
                      return (
                        <tr key={provider.provider_id} style={{ borderBottom: '1px solid #1E233218' }}>
                          <td style={{ padding: '6px 6px', verticalAlign: 'top' }}>
                            <div style={{ color: '#E2E8F0', fontWeight: 700 }}>{provider.display_name}</div>
                            <div style={{ color: '#475569', fontSize: 9, fontFamily: 'monospace' }}>{provider.provider_id}</div>
                          </td>
                          <td style={{ padding: '6px 6px', color: '#94A3B8', verticalAlign: 'top' }}>
                            {provider.provider_type}
                          </td>
                          <td style={{ padding: '6px 6px', color: '#94A3B8', verticalAlign: 'top' }}>
                            {provider.licensing_state}
                          </td>
                          <td style={{ padding: '6px 6px', verticalAlign: 'top' }}>
                            <div><Badge label={st.label} color={st.color} /></div>
                            <div style={{ color: '#64748B', fontSize: 9, marginTop: 3 }}>{st.detail}</div>
                          </td>
                          <td style={{ padding: '6px 6px', textAlign: 'right', color: '#94A3B8', verticalAlign: 'top' }}>
                            {provider.capabilities.length}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>

              {/* Capability resolver: live provider selection / gate reason */}
              <div style={{
                borderTop: '1px solid #1E2332', paddingTop: 12, marginTop: 2,
                display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap',
              }}>
                <span style={{ color: '#64748B', fontSize: 10, letterSpacing: 0.5 }}>RESOLVE CAPABILITY</span>
                <select
                  aria-label="Capability to resolve"
                  value={capability}
                  onChange={e => setCapability(e.target.value)}
                  style={{ ...inp, width: 'auto', minWidth: 190 }}
                >
                  {capabilityOptions.map(cap => <option key={cap} value={cap}>{cap}</option>)}
                </select>
                <Btn
                  onClick={() => resolveMutation.mutate()}
                  disabled={resolveMutation.isPending}
                  color="#60A5FA"
                >
                  {resolveMutation.isPending ? 'Resolving...' : 'Resolve'}
                </Btn>
                {resolveMutation.isError && (
                  <span style={{ color: '#EF4444', fontSize: 10 }}>
                    {(resolveMutation.error as Error).message}
                  </span>
                )}
              </div>
              {resolveMutation.data && (
                <div style={{
                  background: '#0A0D14', border: '1px solid #1E2332', borderRadius: 4,
                  padding: '8px 10px', fontSize: 10, color: '#94A3B8', lineHeight: 1.5,
                }}>
                  <div>
                    <span style={{ color: '#64748B' }}>{resolveMutation.data.capability} → </span>
                    <span style={{
                      color: resolveMutation.data.selected_provider ? '#22C55E' : '#F59E0B',
                      fontWeight: 700,
                    }}>
                      {resolveMutation.data.selected_provider ?? 'No eligible provider'}
                    </span>
                    <span style={{ color: '#64748B' }}> · {resolveMutation.data.reason}</span>
                  </div>
                  {resolveMutation.data.freshness_expectation && (
                    <div style={{ color: '#64748B' }}>
                      Freshness: {resolveMutation.data.freshness_expectation}
                      {resolveMutation.data.alternatives?.length
                        ? ` · Alternatives: ${resolveMutation.data.alternatives.join(', ')}`
                        : ''}
                    </div>
                  )}
                  {(resolveMutation.data.limitations ?? []).slice(0, 2).map((limitation, index) => (
                    <div key={index} style={{ color: '#F59E0B' }}>{limitation}</div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      </section>

      {/* ── AI Provider Chain ─────────────────────────────────────────── */}
      <section>
        <SectionHead
          title="AI PROVIDER CHAIN"
          note="Veda chat fallback order · key values are never returned"
        />
        <div style={{ ...CARD, display: 'flex', flexDirection: 'column', gap: 12 }}>
          {chatProvidersLoading ? (
            <div style={{ color: '#64748B', fontSize: 11 }}>Loading provider chain...</div>
          ) : chatProvidersError || chatProviders?.error ? (
            <div style={{ color: '#EF4444', fontSize: 11 }}>Chat provider configuration unavailable.</div>
          ) : (
            <>
              <div style={{ color: '#64748B', fontSize: 10 }}>
                <span style={{ color: '#E2E8F0', fontWeight: 700 }}>
                  {`${chatProviders?.configured_count ?? 0} of ${chatProviders?.total_count ?? 0} providers configured`}
                </span>
                {chatProviders?.primary
                  ? <> · active primary <span style={{ color: '#22C55E', fontWeight: 700 }}>{chatProviders.primary}</span></>
                  : <> · <span style={{ color: '#F59E0B' }}>no provider configured</span></>}
              </div>
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
                  <thead>
                    <tr style={{ color: '#475569', borderBottom: '1px solid #1E2332' }}>
                      <th style={{ textAlign: 'left', padding: '5px 6px', width: 36 }}>#</th>
                      <th style={{ textAlign: 'left', padding: '5px 6px' }}>Provider</th>
                      <th style={{ textAlign: 'left', padding: '5px 6px' }}>Model</th>
                      <th style={{ textAlign: 'left', padding: '5px 6px' }}>Enabled By</th>
                      <th style={{ textAlign: 'left', padding: '5px 6px' }}>Endpoint</th>
                      <th style={{ textAlign: 'right', padding: '5px 6px' }}>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(chatProviders?.providers ?? []).map(provider => (
                      <tr key={provider.name} style={{ borderBottom: '1px solid #1E233218' }}>
                        <td style={{ padding: '6px 6px', color: '#475569' }}>{provider.priority}</td>
                        <td style={{ padding: '6px 6px' }}>
                          <span style={{ color: '#E2E8F0', fontWeight: 700 }}>{provider.name}</span>
                          {provider.name === chatProviders?.primary && (
                            <span style={{ marginLeft: 6 }}><Badge label="PRIMARY" color="#22C55E" /></span>
                          )}
                        </td>
                        <td style={{ padding: '6px 6px', color: '#94A3B8', fontFamily: 'monospace' }}>
                          {provider.model}
                        </td>
                        <td style={{ padding: '6px 6px', color: '#94A3B8', fontFamily: 'monospace' }}>
                          {provider.env_var}
                        </td>
                        <td style={{ padding: '6px 6px', color: '#64748B', fontFamily: 'monospace' }}>
                          {hostOf(provider.base_url)}
                        </td>
                        <td style={{ padding: '6px 6px', textAlign: 'right' }}>
                          <Badge
                            label={provider.configured ? 'CONFIGURED' : 'NOT SET'}
                            color={provider.configured ? '#22C55E' : '#64748B'}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}

          <div style={{ borderTop: '1px solid #1E2332', paddingTop: 12 }}>
            {chatCapsError ? (
              <div style={{ color: '#EF4444', fontSize: 11 }}>Veda capability policy unavailable.</div>
            ) : (
              <>
                <div style={{ color: '#64748B', fontSize: 10, letterSpacing: 0.5, marginBottom: 8 }}>
                  VEDA CAPABILITY POLICY {chatCaps?.policy_version ? `· ${chatCaps.policy_version}` : ''}
                </div>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <Badge
                    label={`RESEARCH ${chatCaps?.research_runtime_ready ? 'READY' : 'UNAVAILABLE'}`}
                    color={chatCaps?.research_runtime_ready ? '#22C55E' : '#64748B'}
                  />
                  <Badge
                    label={`VOICE ${chatCaps?.voice_enabled === false ? 'DISABLED' : 'ENABLED'}`}
                    color={chatCaps?.voice_enabled === false ? '#64748B' : '#22C55E'}
                  />
                  <Badge
                    label={`ATTACHMENTS ${chatCaps?.attachments_enabled ? 'ENABLED' : 'DISABLED'}`}
                    color={chatCaps?.attachments_enabled ? '#22C55E' : '#64748B'}
                  />
                  <Badge
                    label={`MCP ${chatCaps?.mcp_enabled ? 'ENABLED' : 'DISABLED'}`}
                    color={chatCaps?.mcp_enabled ? '#22C55E' : '#64748B'}
                  />
                  <Badge
                    label={`RESEARCH PROVIDER ${(chatCaps?.default_research_provider ?? '—').toUpperCase()}`}
                    color="#60A5FA"
                  />
                </div>
              </>
            )}
          </div>
        </div>
      </section>

      {/* ── Platform Notes ────────────────────────────────────────────── */}
      <section>
        <SectionHead title="DATA & PLATFORM NOTES" />
        <div style={{ ...CARD, display: 'flex', flexDirection: 'column', gap: 10 }}>
          <Row
            label="Pipeline Schedule"
            value={pipeline?.next_run_ist ? `Next run ${pipeline.next_run_ist}` : 'Mon-Fri 18:00 IST'}
          />
          <Row
            label="Data Store"
            value="data/ (governed local datasets); RSI Cross derived store at data/rsi_cross/"
            mono
          />
          <Row
            label="Provider Credentials"
            value="Stored locally (encrypted for broker auth; .env for provider keys); never returned by the API"
          />
          <Row
            label="Diagnostics"
            value={<a href="/data" style={{ color: '#60A5FA' }}>Open DataControl</a>}
          />
        </div>
      </section>
    </div>
  )
}
