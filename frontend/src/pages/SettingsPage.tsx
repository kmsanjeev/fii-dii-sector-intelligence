import { useEffect, useState, type ReactNode } from 'react'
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

type McpConnectionInfo = {
  provider:        string
  display_name?:   string
  connected:       boolean
  requires_reauth?: boolean
  connected_at?:   string | null
  validated_at?:   string | null
  mode?:           string
  active?:         boolean
  last_error?:     string | null
}

type BrokerStatus = {
  connected:           boolean
  broker:              string | null
  client_id:           string | null
  credentials_set_at:  string | null
  holdings_count:      number
  last_synced:         string | null
  connection_mode?:    string | null
  mcp_active_provider?: string | null
  mcp_connections?:    Record<string, McpConnectionInfo>
}

type McpConnectStart = {
  provider:    string
  connected?:  boolean
  mode?:       string
  auth_url?:   string
  expires_in?: number
  message?:    string
}

type McpVerifyResult = {
  provider:       string
  connected:      boolean
  pending?:       boolean
  holdings_count?: number
  message?:       string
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

async function startMcpConnect(provider: string, force = false): Promise<McpConnectStart> {
  try {
    return (await api.post<McpConnectStart>(
      `/broker/mcp/${provider}/connect`,
      undefined,
      { params: force ? { force: true } : undefined },
    )).data
  } catch (err) {
    throw new Error(getApiErrorDetail(err, `Could not start ${provider} MCP connection`))
  }
}

async function verifyHdfcLogin(): Promise<McpVerifyResult> {
  try {
    return (await api.post<McpVerifyResult>('/broker/mcp/hdfc-sky/verify')).data
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'HDFC Sky login verification failed'))
  }
}

async function disconnectMcpProvider(provider: string): Promise<void> {
  try {
    await api.delete(`/broker/mcp/${provider}`)
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Disconnect failed'))
  }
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

// ── Broker MCP connection panel (Dhan / Zerodha Kite OAuth, HDFC Sky Login tool) ──

type McpProviderId = 'dhan' | 'hdfc-sky' | 'zerodha-kite'

const MCP_PROVIDER_UI: Record<McpProviderId, { label: string; shortName: string; connectLabel: string; badge: string }> = {
  dhan: { label: 'Dhan MCP', shortName: 'Dhan', connectLabel: 'Connect with Dhan MCP', badge: 'MCP · READ-ONLY' },
  'hdfc-sky': { label: 'HDFC Sky MCP', shortName: 'HDFC Sky', connectLabel: 'Connect with HDFC Sky MCP', badge: 'MCP · LOGIN + 2FA' },
  'zerodha-kite': { label: 'Zerodha Kite MCP', shortName: 'Zerodha Kite', connectLabel: 'Connect with Zerodha Kite MCP', badge: 'MCP · READ-ONLY' },
}

function McpConnectPanel({
  provider, info, manifest, initialNotice,
}: {
  provider: McpProviderId
  info?: McpConnectionInfo
  manifest?: ProviderManifest
  initialNotice?: { text: string; ok: boolean } | null
}) {
  const qc = useQueryClient()
  const { label, shortName, connectLabel } = MCP_PROVIDER_UI[provider]
  const [busy, setBusy] = useState(false)
  const [pendingMode, setPendingMode] = useState<'oauth' | 'login_link' | null>(null)
  const [loginUrl, setLoginUrl] = useState('')
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(initialNotice ?? null)

  const connected = !!info?.connected
  const requiresReauth = !!info?.requires_reauth

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['broker-status'] })
    qc.invalidateQueries({ queryKey: ['provider-manifests'] })
  }

  useEffect(() => {
    if (connected && pendingMode) {
      setPendingMode(null)
      setLoginUrl('')
      setMessage({ text: `${label} connected.`, ok: true })
    }
  }, [connected, pendingMode, label])

  useEffect(() => {
    if (!pendingMode) return
    const timer = window.setInterval(() => {
      if (pendingMode === 'login_link') {
        void verifyHdfcLogin().then(res => {
          if (res.connected) {
            setPendingMode(null)
            setLoginUrl('')
            setMessage({
              text: `HDFC Sky MCP connected${res.holdings_count != null ? ` · ${res.holdings_count} holdings` : ''}.`,
              ok: true,
            })
            qc.invalidateQueries({ queryKey: ['broker-status'] })
            qc.invalidateQueries({ queryKey: ['provider-manifests'] })
          }
        }).catch(() => { /* keep waiting while the user completes browser login */ })
      } else {
        qc.invalidateQueries({ queryKey: ['broker-status'] })
      }
    }, 4000)
    return () => window.clearInterval(timer)
  }, [pendingMode, qc])

  async function handleConnect(force = false) {
    setBusy(true)
    setMessage(null)
    try {
      const res = await startMcpConnect(provider, force)
      if (res.connected) {
        setPendingMode(null)
        setLoginUrl('')
        setMessage({ text: res.message ?? `${label} is already connected.`, ok: true })
        invalidate()
        return
      }
      setPendingMode(res.mode === 'login_link' ? 'login_link' : 'oauth')
      if (res.auth_url) {
        setLoginUrl(res.auth_url)
        window.open(res.auth_url, '_blank', 'noopener,noreferrer')
      }
      setMessage({ text: res.message ?? `Complete ${shortName} login in the opened tab; this panel updates automatically.`, ok: true })
    } catch (err) {
      setMessage({ text: getApiErrorDetail(err, `Could not start ${label} login`), ok: false })
    } finally {
      setBusy(false)
    }
  }

  async function handleVerify() {
    setBusy(true)
    try {
      const res = await verifyHdfcLogin()
      if (res.connected) {
        setPendingMode(null)
        setLoginUrl('')
        setMessage({
          text: `HDFC Sky MCP connected${res.holdings_count != null ? ` · ${res.holdings_count} holdings` : ''}.`,
          ok: true,
        })
        invalidate()
      } else {
        setMessage({ text: res.message ?? 'Waiting for HDFC Sky login to complete.', ok: true })
      }
    } catch (err) {
      setMessage({ text: getApiErrorDetail(err, 'HDFC Sky login verification failed'), ok: false })
    } finally {
      setBusy(false)
    }
  }

  async function handleDisconnect() {
    setBusy(true)
    setMessage(null)
    try {
      await disconnectMcpProvider(provider)
      setPendingMode(null)
      setLoginUrl('')
      setMessage({ text: `${label} disconnected.`, ok: true })
      invalidate()
    } catch (err) {
      setMessage({ text: getApiErrorDetail(err, 'Disconnect failed'), ok: false })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ color: '#64748B', fontSize: 10, lineHeight: 1.55 }}>
        {provider === 'dhan'
          ? 'Official Dhan MCP (mcp.dhan.co) via OAuth 2.1 + PKCE. Read-only tools only — trading and alerts tools are blocked by the platform.'
          : provider === 'zerodha-kite'
            ? 'Official Zerodha Kite MCP (mcp.kite.trade) via OAuth 2.1 + PKCE. Read-only tools only — order placement/modification/cancellation, GTT and alert mutations are blocked. Sessions last up to 7 days; reconnect when expired.'
            : 'Official HDFC Sky MCP (api.hdfcsky.com). Connect to open the HDFC Sky login + 2FA page; after login the MCP session is verified with read-only fetchHoldings. Order/alert tools are blocked.'}
      </div>

      {connected && (
        <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap', fontSize: 11, alignItems: 'center' }}>
          <div><span style={{ color: '#64748B' }}>Mode: </span><span style={{ color: '#E2E8F0' }}>read-only MCP</span></div>
          <div><span style={{ color: '#64748B' }}>Connected: </span><span style={{ color: '#94A3B8' }}>{info?.connected_at?.slice(0, 16) ?? '--'}</span></div>
          {info?.validated_at && (
            <div><span style={{ color: '#64748B' }}>Validated: </span><span style={{ color: '#94A3B8' }}>{info.validated_at.slice(0, 16)}</span></div>
          )}
          {info?.active && <Badge label="ACTIVE SYNC BROKER" color="#22C55E" />}
        </div>
      )}
      {connected && (manifest?.limitations ?? []).slice(0, 2).map((limitation, index) => (
        <div key={index} style={{ color: '#F59E0B', fontSize: 10, lineHeight: 1.45 }}>{limitation}</div>
      ))}

      {requiresReauth && !connected && (
        <div style={{ color: '#F59E0B', fontSize: 11, lineHeight: 1.5 }}>
          Session expired — reconnect {label} to resume read-only sync.
          {info?.last_error ? ` (${info.last_error})` : ''}
        </div>
      )}

      {pendingMode && (
        <div style={{ fontSize: 10, color: '#94A3B8', lineHeight: 1.5 }}>
          Waiting for {label} login…{' '}
          {loginUrl && (
            <a href={loginUrl} target="_blank" rel="noreferrer" style={{ color: '#60A5FA' }}>
              Reopen login page
            </a>
          )}
        </div>
      )}

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        {connected ? (
          <>
            <Btn onClick={() => handleConnect(true)} disabled={busy} color="#64748B">
              {busy ? 'Working...' : `Reconnect ${shortName} MCP`}
            </Btn>
            <Btn onClick={handleDisconnect} disabled={busy} color="#EF4444">
              Disconnect
            </Btn>
          </>
        ) : (
          <Btn onClick={() => handleConnect(requiresReauth)} disabled={busy || pendingMode !== null}>
            {busy ? 'Starting...' : connectLabel}
          </Btn>
        )}
        {pendingMode === 'login_link' && (
          <Btn onClick={handleVerify} disabled={busy} color="#60A5FA">
            {busy ? 'Verifying...' : 'Verify login'}
          </Btn>
        )}
        {pendingMode === 'oauth' && (
          <Btn onClick={() => qc.invalidateQueries({ queryKey: ['broker-status'] })} color="#60A5FA">
            Refresh status
          </Btn>
        )}
      </div>

      {message && (
        <div style={{ color: message.ok ? '#22C55E' : '#F59E0B', fontSize: 11 }}>{message.text}</div>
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
  const providerConnections = connections.filter(c => c.provider_id === provider.provider_id)
  const connection = providerConnections.find(c =>
    c.connection_state === 'CONNECTED' && (c.health === 'HEALTHY' || c.entitlement_state === 'ENTITLED'),
  ) ?? providerConnections[0]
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

const CALLBACK_PROVIDER_LABELS: Record<string, string> = {
  dhan: 'Dhan MCP',
  'zerodha-kite': 'Zerodha Kite MCP',
}

function readBrokerCallbackNotice(): { provider: McpProviderId; text: string; ok: boolean } | null {
  if (typeof window === 'undefined') return null
  const params = new URLSearchParams(window.location.search)
  const provider = params.get('broker') ?? ''
  const label = CALLBACK_PROVIDER_LABELS[provider]
  if (!label) return null
  const status = params.get('mcp')
  if (!status) return null
  if (status === 'connected') return { provider: provider as McpProviderId, text: `${label} connected.`, ok: true }
  const reason = (params.get('reason') ?? 'error').replace(/_/g, ' ')
  return { provider: provider as McpProviderId, text: `${label} connection failed (${reason}).`, ok: false }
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
  const [callbackNotice] = useState(() => readBrokerCallbackNotice())
  const resolveMutation = useMutation({ mutationFn: () => resolveCapability(capability) })

  const manifests = providerData?.providers ?? []
  const connections = providerData?.connections ?? []
  const brokerManifests = manifests.filter(p => p.provider_type === 'BROKER')
  const mcpConnections = brokerStatus?.mcp_connections ?? {}
  const dhanInfo = mcpConnections.dhan
  const hdfcInfo = mcpConnections['hdfc-sky']
  const kiteInfo = mcpConnections['zerodha-kite']
  const dhanManifest = manifests.find(p => p.provider_id === 'dhan')
  const hdfcManifest = manifests.find(p => p.provider_id === 'hdfc-sky')
  const kiteManifest = manifests.find(p => p.provider_id === 'zerodha-kite')
  const dhanConnected = !!dhanInfo?.connected
  const hdfcConnected = !!hdfcInfo?.connected
  const kiteConnected = !!kiteInfo?.connected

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
          note="Read-only broker MCP connections · ORDER_EXECUTE is prohibited by platform policy"
        />
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <BrokerCard
            name="Dhan"
            logo="D"
            status={dhanConnected ? 'CONNECTED' : 'DISCONNECTED'}
            badge={dhanInfo?.requires_reauth
              ? <Badge label="REAUTH REQUIRED" color="#F59E0B" />
              : <Badge label={MCP_PROVIDER_UI.dhan.badge} color="#60A5FA" />}
            defaultOpen={!dhanConnected}
          >
            <McpConnectPanel
              provider="dhan"
              info={dhanInfo}
              manifest={dhanManifest}
              initialNotice={callbackNotice?.provider === 'dhan' ? callbackNotice : null}
            />
          </BrokerCard>
          <BrokerCard
            name="Zerodha Kite"
            logo="Z"
            status={kiteConnected ? 'CONNECTED' : 'DISCONNECTED'}
            badge={kiteInfo?.requires_reauth
              ? <Badge label="REAUTH REQUIRED" color="#F59E0B" />
              : <Badge label={MCP_PROVIDER_UI['zerodha-kite'].badge} color="#60A5FA" />}
            defaultOpen={!kiteConnected}
          >
            <McpConnectPanel
              provider="zerodha-kite"
              info={kiteInfo}
              manifest={kiteManifest}
              initialNotice={callbackNotice?.provider === 'zerodha-kite' ? callbackNotice : null}
            />
          </BrokerCard>
          <BrokerCard
            name="HDFC Sky"
            logo="H"
            status={hdfcConnected ? 'CONNECTED' : 'DISCONNECTED'}
            badge={hdfcInfo?.requires_reauth
              ? <Badge label="REAUTH REQUIRED" color="#F59E0B" />
              : <Badge label={MCP_PROVIDER_UI['hdfc-sky'].badge} color="#60A5FA" />}
            defaultOpen={!hdfcConnected}
          >
            <McpConnectPanel
              provider="hdfc-sky"
              info={hdfcInfo}
              manifest={hdfcManifest}
            />
          </BrokerCard>
          {brokerManifests.filter(p => !(p.provider_id in MCP_PROVIDER_UI)).map(provider => (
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
