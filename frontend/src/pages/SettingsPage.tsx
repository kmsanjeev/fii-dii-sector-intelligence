import { Fragment, useEffect, useState, type ReactNode } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, fetchHealth, getApiErrorDetail } from '../api/client'
import { BrokerLogo } from '../components/BrokerLogo'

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
  account_count?:  number
  short_code?:     string | null
}

type BrokerAccountInfo = {
  provider:           string
  account_key:        string
  short_code?:        string | null
  label?:             string | null
  display_name?:      string
  account_display_name?: string
  connected:          boolean
  requires_reauth?:   boolean
  active?:            boolean
  connected_at?:      string | null
  validated_at?:      string | null
  last_error?:        string | null
  holdings_count?:    number
  positions_count?:   number
  last_synced?:       string | null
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
  active_account?:     string | null
  mcp_connections?:    Record<string, McpConnectionInfo>
  accounts?:           BrokerAccountInfo[]
}

type McpConnectStart = {
  provider:    string
  connected?:  boolean
  mode?:       string
  auth_url?:   string
  expires_in?: number
  message?:    string
  account_key?: string | null
  short_code?:  string | null
}

type McpVerifyResult = {
  provider:        string
  connected:       boolean
  pending?:        boolean
  holdings_count?: number
  positions_count?: number
  message?:        string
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

type McpConnectOptions = {
  ucc?: string
  shortCode?: string
  label?: string
  accountId?: string
}

async function startMcpConnect(
  provider: string,
  force = false,
  opts: McpConnectOptions = {},
): Promise<McpConnectStart> {
  try {
    const body: Record<string, string> = {}
    if (opts.ucc) body.ucc = opts.ucc
    if (opts.shortCode) body.short_code = opts.shortCode
    if (opts.label) body.label = opts.label
    if (opts.accountId) body.account_id = opts.accountId
    const payload = Object.keys(body).length ? body : undefined
    return (await api.post<McpConnectStart>(
      `/broker/mcp/${provider}/connect`,
      payload,
      { params: force ? { force: true } : undefined },
    )).data
  } catch (err) {
    throw new Error(getApiErrorDetail(err, `Could not start ${provider} MCP connection`))
  }
}

async function disconnectMcpProvider(provider: string): Promise<void> {
  try {
    await api.delete(`/broker/mcp/${provider}`)
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Disconnect failed'))
  }
}

async function updateBrokerAccount(accountKey: string, body: { short_code?: string; label?: string }): Promise<void> {
  try {
    await api.patch(`/broker/accounts/${encodeURIComponent(accountKey)}`, body)
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Account update failed'))
  }
}

async function disconnectBrokerAccount(accountKey: string): Promise<void> {
  try {
    await api.delete(`/broker/accounts/${encodeURIComponent(accountKey)}`)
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

type McpProviderId =
  | 'dhan' | 'hdfc-sky' | 'zerodha-kite'
  | 'groww' | 'upstox' | 'indmoney' | 'kotak-neo' | 'motilal-oswal'
type ApiProviderId = 'angel-one' | 'icici-securities' | 'paytm-money' | 'delta-exchange'
type BrokerProviderId = McpProviderId | ApiProviderId

const API_PROVIDER_IDS: ApiProviderId[] = ['angel-one', 'icici-securities', 'paytm-money', 'delta-exchange']
const isApiProvider = (id: BrokerProviderId): id is ApiProviderId =>
  (API_PROVIDER_IDS as string[]).includes(id)

const MCP_PROVIDER_UI: Record<McpProviderId, {
  label: string; shortName: string; connectLabel: string; badge: string
  mode: 'oauth' | 'login_link'; description: string; needsUcc?: boolean
}> = {
  dhan: {
    label: 'Dhan MCP', shortName: 'Dhan', connectLabel: 'Connect with Dhan MCP', badge: 'MCP · READ-ONLY',
    mode: 'oauth',
    description: 'Official Dhan MCP (mcp.dhan.co) via OAuth 2.1 + PKCE. Read-only tools only — trading and alerts tools are blocked by the platform.',
  },
  'hdfc-sky': {
    label: 'HDFC Sky MCP', shortName: 'HDFC Sky', connectLabel: 'Connect with HDFC Sky MCP', badge: 'MCP · LOGIN + 2FA',
    mode: 'login_link',
    description: 'Official HDFC Sky MCP (api.hdfcsky.com). Connect to open the HDFC Sky login + 2FA page; after login the MCP session is verified with read-only fetchHoldings and stored encrypted.',
  },
  'zerodha-kite': {
    label: 'Zerodha Kite MCP', shortName: 'Zerodha Kite', connectLabel: 'Connect with Zerodha Kite MCP', badge: 'MCP · READ-ONLY',
    mode: 'oauth',
    description: 'Official Zerodha Kite MCP (mcp.kite.trade) via OAuth 2.1 + PKCE. Read-only tools only — order placement/modification/cancellation, GTT and alert mutations are blocked by the platform.',
  },
  groww: {
    label: 'Groww MCP', shortName: 'Groww', connectLabel: 'Connect with Groww MCP', badge: 'MCP · OAUTH 2.1',
    mode: 'oauth',
    description: 'Official Groww MCP (mcp.groww.in) via OAuth 2.1 + PKCE. Session lasts about a day and returns through the local callback on localhost:52155. Only discovered read-only portfolio tools are called — order/modify tools are blocked.',
  },
  upstox: {
    label: 'Upstox MCP', shortName: 'Upstox', connectLabel: 'Connect with Upstox MCP', badge: 'MCP · READ-ONLY',
    mode: 'oauth',
    description: 'Official Upstox MCP (mcp.upstox.com) via OAuth 2.1 + PKCE with refresh tokens. Read-only by design (holdings, positions, funds, orders) and requires daily re-authorization.',
  },
  indmoney: {
    label: 'INDmoney MCP', shortName: 'INDmoney', connectLabel: 'Connect with INDmoney MCP', badge: 'MCP · READ-ONLY',
    mode: 'oauth',
    description: 'Official INDmoney MCP (mcp.indmoney.com) via OAuth 2.1 + PKCE with portfolio:read scope. Read-only by design — no trade, transfer or setting-change capability exists.',
  },
  'kotak-neo': {
    label: 'Kotak Neo MCP', shortName: 'Kotak Neo', connectLabel: 'Start Kotak Neo login', badge: 'MCP · QR LOGIN',
    mode: 'login_link', needsUcc: true,
    description: 'Official Kotak Neo MCP (neo.kotaksecurities.com). Enter your 5-character UCC, open the login link and scan the QR in the Kotak Neo app (Profile -> Web Login), then verify. The server exposes no order tools.',
  },
  'motilal-oswal': {
    label: 'Motilal Oswal MCP', shortName: 'Motilal Oswal', connectLabel: 'Connect with Motilal Oswal MCP', badge: 'MCP · LOGIN LINK',
    mode: 'login_link',
    description: 'Official Motilal Oswal MCP (mcp.motilaloswal.com). Open the login link, sign in, then verify. Strict read-only allowlist — place/modify/cancel/convert tools are blocked by the platform.',
  },
}

type ApiField = {
  key: string
  label: string
  secret?: boolean
  placeholder?: string
  maxLength?: number
  options?: { value: string; label: string }[]
  defaultValue?: string
}

const API_PROVIDER_UI: Record<ApiProviderId, {
  label: string; shortName: string; connectLabel: string; badge: string
  description: string; portalUrl: string; portalLabel: string; fields: ApiField[]; hint: string
}> = {
  'angel-one': {
    label: 'Angel One SmartAPI', shortName: 'Angel One', connectLabel: 'Connect Angel One SmartAPI', badge: 'SMARTAPI · READ-ONLY',
    description: 'Angel One has no official MCP server; this uses the official read-only SmartAPI holdings/positions endpoints.',
    portalUrl: 'https://smartapi.angelone.in/docs', portalLabel: 'SmartAPI docs',
    fields: [
      { key: 'api_key', label: 'API key', secret: true, placeholder: 'SmartAPI private key' },
      { key: 'client_id', label: 'Client code', placeholder: 'e.g. A123456' },
      { key: 'pin', label: 'PIN', secret: true, placeholder: 'Trading PIN' },
      { key: 'totp', label: 'TOTP code', placeholder: '6-digit code', maxLength: 6 },
    ],
    hint: 'Create an API key + TOTP at smartapi.angelone.in. PIN and TOTP are used once to obtain a daily session and are never stored. Token expires at midnight IST.',
  },
  'icici-securities': {
    label: 'ICICI Securities Breeze', shortName: 'ICICI Securities', connectLabel: 'Connect ICICI Securities Breeze', badge: 'BREEZE API · READ-ONLY',
    description: 'ICICI Securities has no official MCP server; this uses the official read-only Breeze portfolio endpoints.',
    portalUrl: 'https://api.icicidirect.com/breezeapi/documents/index.html', portalLabel: 'Breeze docs',
    fields: [
      { key: 'app_key', label: 'AppKey', placeholder: 'Breeze AppKey' },
      { key: 'secret_key', label: 'SecretKey', secret: true, placeholder: 'Breeze SecretKey' },
      { key: 'session_token', label: 'API session token', secret: true, placeholder: 'API_Session from login redirect' },
    ],
    hint: 'Register an app at api.icicidirect.com/apiuser/home, open https://api.icicidirect.com/apiuser/login?api_key=<AppKey>, then paste the API_Session value from the redirect URL. Session expires daily.',
  },
  'paytm-money': {
    label: 'Paytm Money Open API', shortName: 'Paytm Money', connectLabel: 'Connect Paytm Money Open API', badge: 'OPEN API · READ-ONLY',
    description: 'Paytm Money has no official MCP server; this uses the official read-only Open API holdings/positions endpoints.',
    portalUrl: 'https://developer.paytmmoney.com/docs/api', portalLabel: 'Open API docs',
    fields: [
      { key: 'api_key', label: 'API key', placeholder: 'Paytm Money API key' },
      { key: 'api_secret', label: 'API secret', secret: true, placeholder: 'API secret key' },
      { key: 'request_token', label: 'Request token', secret: true, placeholder: 'request_token from redirect URL' },
    ],
    hint: 'Create an app at developer.paytmmoney.com, open https://login.paytmmoney.com/merchant-login?apiKey=<API key>, then paste the request_token from the redirect URL. API secret and request token are discarded after exchanging for a daily session.',
  },
  'delta-exchange': {
    label: 'Delta Exchange India API', shortName: 'Delta Exchange', connectLabel: 'Connect Delta Exchange API', badge: 'DELTA API · READ-ONLY GET',
    description: 'Global broker · Delta Exchange India (crypto derivatives: perpetuals, futures, options). Uses the official REST API at api.india.delta.exchange with HMAC-SHA256 signed read-only GET requests (wallet balances, margined positions). No order, cancel or transfer endpoint exists in this integration.',
    portalUrl: 'https://www.delta.exchange/app/account/manageapikeys', portalLabel: 'Delta API keys',
    fields: [
      { key: 'api_key', label: 'API key', placeholder: 'Delta Exchange API key' },
      { key: 'api_secret', label: 'API secret', secret: true, placeholder: 'Shown once at creation' },
      {
        key: 'environment', label: 'Environment',
        options: [
          { value: 'india_prod', label: 'India Production (api.india.delta.exchange)' },
          { value: 'india_testnet', label: 'India Testnet (demo)' },
        ],
        defaultValue: 'india_prod',
      },
    ],
    hint: 'Create an API key at delta.exchange → API Management. Whitelist your IP. Account reads may require account read access (Delta docs note Trading permission for wallet/positions; the platform only calls read-only GET endpoints and never places orders). Credentials are stored encrypted locally; API secret is never returned.',
  },
}

async function verifyMcpLogin(provider: McpProviderId, accountKey?: string | null): Promise<McpVerifyResult> {
  try {
    if (accountKey) {
      return (await api.post<McpVerifyResult>(
        `/broker/mcp/${provider}/verify`,
        undefined,
        { params: { account_id: accountKey } },
      )).data
    }
    return (await api.post<McpVerifyResult>(`/broker/mcp/${provider}/verify`)).data
  } catch (err) {
    throw new Error(getApiErrorDetail(err, `${MCP_PROVIDER_UI[provider].label} login verification failed`))
  }
}

async function connectOfficialApi(
  provider: ApiProviderId,
  creds: Record<string, string>,
  meta: { short_code?: string; account_id?: string } = {},
): Promise<McpVerifyResult> {
  try {
    const payload: Record<string, string> = { ...creds }
    if (meta.short_code) payload.short_code = meta.short_code
    if (meta.account_id) payload.account_id = meta.account_id
    return (await api.post<McpVerifyResult>(`/broker/official-api/${provider}/connect`, payload)).data
  } catch (err) {
    throw new Error(getApiErrorDetail(err, `Could not connect ${API_PROVIDER_UI[provider].label}`))
  }
}

async function disconnectOfficialApi(provider: ApiProviderId): Promise<void> {
  try {
    await api.delete(`/broker/official-api/${provider}`)
  } catch (err) {
    throw new Error(getApiErrorDetail(err, 'Disconnect failed'))
  }
}

function McpConnectPanel({
  provider, info, manifest, initialNotice, accounts = [],
}: {
  provider: McpProviderId
  info?: McpConnectionInfo
  manifest?: ProviderManifest
  initialNotice?: { text: string; ok: boolean } | null
  accounts?: BrokerAccountInfo[]
}) {
  const qc = useQueryClient()
  const cfg = MCP_PROVIDER_UI[provider]
  const { label, shortName, connectLabel } = cfg
  const providerAccounts = accounts.filter(a => a.provider === provider)
  const [busy, setBusy] = useState(false)
  const [pendingMode, setPendingMode] = useState<'oauth' | 'login_link' | null>(null)
  const [loginUrl, setLoginUrl] = useState('')
  const [ucc, setUcc] = useState('')
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(initialNotice ?? null)
  const [pendingAccountKey, setPendingAccountKey] = useState<string | null>(null)
  const [pendingBaselineValidated, setPendingBaselineValidated] = useState<string | null>(null)
  const [incognitoRequired, setIncognitoRequired] = useState(false)
  const [copyMsg, setCopyMsg] = useState('')
  const [accountCode, setAccountCode] = useState('')
  const [editingAccount, setEditingAccount] = useState<string | null>(null)
  const [editCode, setEditCode] = useState('')

  const connected = !!info?.connected
  const requiresReauth = !!info?.requires_reauth

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['broker-status'] })
    qc.invalidateQueries({ queryKey: ['provider-manifests'] })
  }

  useEffect(() => {
    if (!pendingMode || !pendingAccountKey) return
    const hit = (accounts || []).find(a => a.account_key === pendingAccountKey && a.connected)
    if (!hit) return
    if (pendingBaselineValidated && hit.validated_at === pendingBaselineValidated) return
    setPendingMode(null)
    setLoginUrl('')
    setIncognitoRequired(false)
    setPendingAccountKey(null)
    setPendingBaselineValidated(null)
    setCopyMsg('')
    const code = hit.short_code ? ` ${hit.short_code}` : ''
    setMessage({
      text: `${label}${code} connected${hit.holdings_count != null ? ` · ${hit.holdings_count} holdings` : ''}.`,
      ok: true,
    })
    qc.invalidateQueries({ queryKey: ['broker-status'] })
    qc.invalidateQueries({ queryKey: ['provider-manifests'] })
  }, [pendingMode, pendingAccountKey, pendingBaselineValidated, accounts, label, qc])

  useEffect(() => {
    if (!pendingMode) return
    const timer = window.setInterval(() => {
      if (pendingMode === 'login_link') {
        void verifyMcpLogin(provider, pendingAccountKey).then(res => {
          if (res.connected) {
            setPendingMode(null)
            setLoginUrl('')
            setPendingAccountKey(null)
            setMessage({
              text: `${label} connected${res.holdings_count != null ? ` · ${res.holdings_count} holdings` : ''}.`,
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
  }, [pendingMode, provider, pendingAccountKey, label, qc])

  async function handleConnect(force = false, accountId?: string) {
    if (cfg.needsUcc && ucc.trim().length !== 5) {
      setMessage({ text: `${label} requires your 5-character UCC / client code.`, ok: false })
      return
    }
    const code = !accountId ? accountCode.trim().toUpperCase() : ''
    if (!accountId) {
      if (providerAccounts.length > 0 && !code) {
        setMessage({ text: `Enter account initials (2-6 letters/numbers) for the new ${shortName} account.`, ok: false })
        return
      }
      if (code && !/^[A-Z0-9]{2,6}$/.test(code)) {
        setMessage({ text: 'Account initials must be 2-6 letters/numbers (e.g. SK, PD, HUF).', ok: false })
        return
      }
    }
    setBusy(true)
    setMessage(null)
    setCopyMsg('')
    const baseline = accountId
      ? (providerAccounts.find(a => a.account_key === accountId)?.validated_at ?? null)
      : null
    setPendingBaselineValidated(baseline)
    try {
      const res = await startMcpConnect(provider, force, {
        ucc: cfg.needsUcc ? ucc.trim().toUpperCase() : undefined,
        shortCode: code || undefined,
        accountId: accountId || undefined,
      })
      if (res.connected) {
        setPendingMode(null)
        setLoginUrl('')
        setPendingAccountKey(null)
        setPendingBaselineValidated(null)
        setIncognitoRequired(false)
        setMessage({ text: res.message ?? `${label} is already connected.`, ok: true })
        invalidate()
        return
      }
      setPendingMode(res.mode === 'login_link' ? 'login_link' : 'oauth')
      setPendingAccountKey(res.account_key ?? accountId ?? null)
      const additional = providerAccounts.length > 0 || !!accountId
      setIncognitoRequired(additional)
      if (res.auth_url) {
        setLoginUrl(res.auth_url)
        if (additional) {
          setMessage({
            text: `${shortName} login link ready. Open it in an Incognito/Private window so ${shortName} does not reuse the currently signed-in session.`,
            ok: true,
          })
        } else {
          window.open(res.auth_url, '_blank', 'noopener,noreferrer')
          setMessage({ text: res.message ?? `Complete ${shortName} login in the opened tab; this panel updates automatically.`, ok: true })
        }
      } else {
        setMessage({ text: res.message ?? `Complete ${shortName} login in the opened tab; this panel updates automatically.`, ok: true })
      }
      if (!accountId) setAccountCode('')
    } catch (err) {
      setMessage({ text: getApiErrorDetail(err, `Could not start ${label} login`), ok: false })
    } finally {
      setBusy(false)
    }
  }

  async function handleVerify() {
    setBusy(true)
    try {
      const res = await verifyMcpLogin(provider, pendingAccountKey)
      if (res.connected) {
        setPendingMode(null)
        setLoginUrl('')
        setPendingAccountKey(null)
        setPendingBaselineValidated(null)
        setMessage({
          text: `${label} connected${res.holdings_count != null ? ` · ${res.holdings_count} holdings` : ''}.`,
          ok: true,
        })
        invalidate()
      } else {
        setMessage({ text: res.message ?? `Waiting for ${label} login to complete.`, ok: true })
      }
    } catch (err) {
      setMessage({ text: getApiErrorDetail(err, `${label} login verification failed`), ok: false })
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
      setIncognitoRequired(false)
      setMessage({ text: `${label} disconnected.`, ok: true })
      invalidate()
    } catch (err) {
      setMessage({ text: getApiErrorDetail(err, 'Disconnect failed'), ok: false })
    } finally {
      setBusy(false)
    }
  }

  async function handleDisconnectAccount(acc: BrokerAccountInfo) {
    setBusy(true)
    setMessage(null)
    try {
      await disconnectBrokerAccount(acc.account_key)
      setMessage({ text: `${shortName} MCP ${acc.short_code || 'MAIN'} disconnected.`, ok: true })
      invalidate()
    } catch (err) {
      setMessage({ text: getApiErrorDetail(err, 'Disconnect failed'), ok: false })
    } finally {
      setBusy(false)
    }
  }

  async function handleRenameAccount(acc: BrokerAccountInfo) {
    const code = editCode.trim().toUpperCase()
    if (!/^[A-Z0-9]{2,6}$/.test(code)) {
      setMessage({ text: 'Account initials must be 2-6 letters/numbers (e.g. SK, PD, HUF).', ok: false })
      return
    }
    setBusy(true)
    setMessage(null)
    try {
      await updateBrokerAccount(acc.account_key, { short_code: code })
      setEditingAccount(null)
      setMessage({ text: `${shortName} MCP account initials updated to ${code}.`, ok: true })
      invalidate()
    } catch (err) {
      setMessage({ text: getApiErrorDetail(err, 'Account update failed'), ok: false })
    } finally {
      setBusy(false)
    }
  }

  function copyLoginLink() {
    if (!loginUrl) return
    try {
      const clip = navigator.clipboard
      if (clip?.writeText) {
        clip.writeText(loginUrl).then(() => setCopyMsg('Copied')).catch(() => setCopyMsg('Copy manually'))
      } else {
        setCopyMsg('Copy manually')
      }
    } catch {
      setCopyMsg('Copy manually')
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ color: '#64748B', fontSize: 10, lineHeight: 1.55 }}>
        {cfg.description}
      </div>

      {connected && (
        <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap', fontSize: 11, alignItems: 'center' }}>
          <div><span style={{ color: '#64748B' }}>Mode: </span><span style={{ color: '#E2E8F0' }}>read-only MCP</span></div>
          {providerAccounts.length <= 1 && (
            <div><span style={{ color: '#64748B' }}>Connected: </span><span style={{ color: '#94A3B8' }}>{info?.connected_at?.slice(0, 16) ?? '--'}</span></div>
          )}
          {providerAccounts.length <= 1 && info?.validated_at && (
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

      {cfg.needsUcc && !connected && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <label htmlFor={`ucc-${provider}`} style={{ color: '#64748B', fontSize: 10 }}>Kotak Neo UCC</label>
          <input
            id={`ucc-${provider}`}
            aria-label="Kotak Neo UCC"
            data-testid="kotak-ucc-input"
            value={ucc}
            onChange={e => setUcc(e.target.value.toUpperCase().slice(0, 5))}
            placeholder="5-character UCC"
            maxLength={5}
            autoComplete="off"
            style={{ background: '#0A0D14', border: '1px solid #263043', borderRadius: 4, color: '#E2E8F0', padding: '4px 8px', fontSize: 11, outline: 'none', width: 150 }}
          />
        </div>
      )}

      {providerAccounts.length > 0 && (
        <div data-testid="broker-accounts-list" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div style={{ color: '#64748B', fontSize: 9.5, letterSpacing: 0.8, fontWeight: 700 }}>
            CONNECTED {shortName.toUpperCase()} ACCOUNTS ({providerAccounts.length})
          </div>
          {providerAccounts.map(acc => {
            const code = acc.short_code || 'MAIN'
            const editing = editingAccount === acc.account_key
            return (
              <div key={acc.account_key} style={{
                display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap',
                padding: '6px 8px', border: '1px solid #1E2332', borderRadius: 5, background: '#0A0D14',
              }}>
                <Badge label={code} color="#60A5FA" />
                <span style={{ color: acc.connected ? '#22C55E' : '#F59E0B', fontSize: 10, fontWeight: 700 }}>
                  {acc.connected ? 'CONNECTED' : acc.requires_reauth ? 'REAUTH REQUIRED' : 'DISCONNECTED'}
                </span>
                {acc.active && <Badge label="ACTIVE" color="#22C55E" />}
                {acc.holdings_count != null && (
                  <span style={{ color: '#64748B', fontSize: 9.5 }}>{acc.holdings_count} holdings</span>
                )}
                {editing ? (
                  <>
                    <input
                      aria-label={`Account initials for ${code}`}
                      value={editCode}
                      onChange={e => setEditCode(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 6))}
                      maxLength={6}
                      style={{ ...inp, width: 78 }}
                    />
                    <button style={SMALL_BTN} onClick={() => handleRenameAccount(acc)} disabled={busy}>Save</button>
                    <button style={SMALL_BTN} onClick={() => setEditingAccount(null)} disabled={busy}>Cancel</button>
                  </>
                ) : (
                  <>
                    <button style={SMALL_BTN} onClick={() => { setEditingAccount(acc.account_key); setEditCode(code) }} disabled={busy}>
                      Rename
                    </button>
                    <button style={SMALL_BTN} onClick={() => handleConnect(!acc.connected, acc.account_key)} disabled={busy}>
                      Reconnect
                    </button>
                    <button
                      style={{ ...SMALL_BTN, borderColor: '#7F1D1D', color: '#F87171', background: 'rgba(239,68,68,.08)' }}
                      onClick={() => handleDisconnectAccount(acc)}
                      disabled={busy}
                    >
                      Disconnect
                    </button>
                  </>
                )}
              </div>
            )
          })}
        </div>
      )}

      {pendingMode && (
        <div style={{ fontSize: 10, color: '#94A3B8', lineHeight: 1.5 }}>
          {incognitoRequired && (
            <div data-testid="account-incognito-note" style={{ color: '#F59E0B', marginBottom: 3 }}>
              Incognito required: open this {shortName} login link in an Incognito/Private window so {shortName} does not reuse the currently signed-in account.
            </div>
          )}
          Waiting for {label} login…{' '}
          {loginUrl && (
            <a href={loginUrl} target="_blank" rel="noreferrer" style={{ color: '#60A5FA' }}>
              Reopen login page
            </a>
          )}
          {incognitoRequired && loginUrl && (
            <button
              type="button"
              onClick={copyLoginLink}
              style={{ marginLeft: 8, background: 'transparent', border: 'none', padding: 0, cursor: 'pointer', color: '#93C5FD', fontSize: 10, textDecoration: 'underline' }}
            >
              Copy login link
            </button>
          )}
          {copyMsg && <span style={{ marginLeft: 6, color: '#22C55E' }}>{copyMsg}</span>}
        </div>
      )}

      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <label htmlFor={`${provider}-account-code`} style={{ color: '#64748B', fontSize: 10 }}>
          Account initials
        </label>
        <input
          id={`${provider}-account-code`}
          aria-label={`${shortName} account initials`}
          data-testid={`${provider}-account-code`}
          value={accountCode}
          onChange={e => setAccountCode(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 6))}
          placeholder={providerAccounts.length ? 'e.g. PD, HUF' : 'e.g. SK (blank = MAIN)'}
          maxLength={6}
          autoComplete="off"
          style={{ ...inp, width: 150 }}
        />
        <Btn onClick={() => handleConnect(false)} disabled={busy || pendingMode !== null}>
          {busy ? 'Starting...' : (providerAccounts.length > 0 ? `Add another ${shortName} account` : connectLabel)}
        </Btn>
        <span style={{ color: '#475569', fontSize: 9.5 }}>
          2-6 letters/numbers · editable later · renamed anytime
        </span>
        {providerAccounts.length > 0 && (
          <span style={{ color: '#F59E0B', fontSize: 9.5 }}>
            Use an Incognito/Private window for additional {shortName} logins.
          </span>
        )}
      </div>

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        {providerAccounts.length === 0 && connected ? (
          <>
            <Btn onClick={() => handleConnect(true)} disabled={busy} color="#64748B">
              {busy ? 'Working...' : `Reconnect ${shortName} MCP`}
            </Btn>
            <Btn onClick={handleDisconnect} disabled={busy} color="#EF4444">
              Disconnect
            </Btn>
          </>
        ) : null}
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

function ApiConnectPanel({
  provider, info, manifest, accounts = [],
}: {
  provider: ApiProviderId
  info?: McpConnectionInfo
  manifest?: ProviderManifest
  accounts?: BrokerAccountInfo[]
}) {
  const qc = useQueryClient()
  const cfg = API_PROVIDER_UI[provider]
  const providerAccounts = accounts.filter(a => a.provider === provider)
  const [fields, setFields] = useState<Record<string, string>>({})
  const [accountCode, setAccountCode] = useState('')
  const [reconnectAccountKey, setReconnectAccountKey] = useState<string | null>(null)
  const [editingAccount, setEditingAccount] = useState<string | null>(null)
  const [editCode, setEditCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [showForm, setShowForm] = useState(false)
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null)
  const connected = !!info?.connected
  const requiresReauth = !!info?.requires_reauth
  const fieldValue = (f: ApiField) =>
    fields[f.key] ?? (f.options?.length ? (f.defaultValue ?? f.options[0].value) : '')

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['broker-status'] })
    qc.invalidateQueries({ queryKey: ['provider-manifests'] })
  }

  async function handleConnect() {
    const missing = cfg.fields.find(f => !(fieldValue(f) ?? '').trim())
    if (missing) {
      setMessage({ text: `${missing.label} is required.`, ok: false })
      return
    }
    const code = accountCode.trim().toUpperCase()
    if (!reconnectAccountKey) {
      if (providerAccounts.length > 0 && !code) {
        setMessage({ text: `Enter account initials (2-6 letters/numbers) for the new ${cfg.shortName} account.`, ok: false })
        return
      }
      if (code && !/^[A-Z0-9]{2,6}$/.test(code)) {
        setMessage({ text: 'Account initials must be 2-6 letters/numbers (e.g. SK, PD, HUF).', ok: false })
        return
      }
    }
    setBusy(true)
    setMessage(null)
    try {
      const payload: Record<string, string> = {}
      for (const f of cfg.fields) payload[f.key] = (fieldValue(f) ?? '').trim()
      const res = await connectOfficialApi(provider, payload, {
        short_code: !reconnectAccountKey && code ? code : undefined,
        account_id: reconnectAccountKey || undefined,
      })
      setFields({})
      setAccountCode('')
      setReconnectAccountKey(null)
      setShowForm(false)
      setMessage({
        text: `${cfg.label} connected${res.holdings_count != null ? ` · ${res.holdings_count} holdings` : ''}${res.positions_count != null ? ` · ${res.positions_count} open positions` : ''}.`,
        ok: true,
      })
      invalidate()
    } catch (err) {
      setMessage({ text: getApiErrorDetail(err, `Could not connect ${cfg.label}`), ok: false })
    } finally {
      setBusy(false)
    }
  }

  async function handleDisconnect() {
    setBusy(true)
    setMessage(null)
    try {
      await disconnectOfficialApi(provider)
      setFields({})
      setShowForm(false)
      setMessage({ text: `${cfg.label} disconnected.`, ok: true })
      invalidate()
    } catch (err) {
      setMessage({ text: getApiErrorDetail(err, 'Disconnect failed'), ok: false })
    } finally {
      setBusy(false)
    }
  }

  async function handleDisconnectAccount(acc: BrokerAccountInfo) {
    setBusy(true)
    setMessage(null)
    try {
      await disconnectBrokerAccount(acc.account_key)
      setMessage({ text: `${cfg.label} ${acc.short_code || 'MAIN'} disconnected.`, ok: true })
      invalidate()
    } catch (err) {
      setMessage({ text: getApiErrorDetail(err, 'Disconnect failed'), ok: false })
    } finally {
      setBusy(false)
    }
  }

  async function handleRenameAccount(acc: BrokerAccountInfo) {
    const code = editCode.trim().toUpperCase()
    if (!/^[A-Z0-9]{2,6}$/.test(code)) {
      setMessage({ text: 'Account initials must be 2-6 letters/numbers (e.g. SK, PD, HUF).', ok: false })
      return
    }
    setBusy(true)
    setMessage(null)
    try {
      await updateBrokerAccount(acc.account_key, { short_code: code })
      setEditingAccount(null)
      setMessage({ text: `${cfg.label} account initials updated to ${code}.`, ok: true })
      invalidate()
    } catch (err) {
      setMessage({ text: getApiErrorDetail(err, 'Account update failed'), ok: false })
    } finally {
      setBusy(false)
    }
  }

  const formVisible = !connected || showForm || providerAccounts.length > 0

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ color: '#64748B', fontSize: 10, lineHeight: 1.55 }}>
        {cfg.description}{' '}
        <a href={cfg.portalUrl} target="_blank" rel="noreferrer" style={{ color: '#60A5FA' }}>{cfg.portalLabel} ↗</a>
      </div>

      {connected && (
        <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap', fontSize: 11, alignItems: 'center' }}>
          <div><span style={{ color: '#64748B' }}>Mode: </span><span style={{ color: '#E2E8F0' }}>read-only official API</span></div>
          {providerAccounts.length <= 1 && (
            <div><span style={{ color: '#64748B' }}>Connected: </span><span style={{ color: '#94A3B8' }}>{info?.connected_at?.slice(0, 16) ?? '--'}</span></div>
          )}
          {providerAccounts.length <= 1 && info?.validated_at && (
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
          Session expired — reconnect {cfg.label} to resume read-only sync.
          {info?.last_error ? ` (${info.last_error})` : ''}
        </div>
      )}

      {providerAccounts.length > 0 && (
        <div data-testid="broker-accounts-list" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div style={{ color: '#64748B', fontSize: 9.5, letterSpacing: 0.8, fontWeight: 700 }}>
            CONNECTED {cfg.shortName.toUpperCase()} ACCOUNTS ({providerAccounts.length})
          </div>
          {providerAccounts.map(acc => {
            const code = acc.short_code || 'MAIN'
            const editing = editingAccount === acc.account_key
            return (
              <div key={acc.account_key} style={{
                display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap',
                padding: '6px 8px', border: '1px solid #1E2332', borderRadius: 5, background: '#0A0D14',
              }}>
                <Badge label={code} color="#60A5FA" />
                <span style={{ color: acc.connected ? '#22C55E' : '#F59E0B', fontSize: 10, fontWeight: 700 }}>
                  {acc.connected ? 'CONNECTED' : acc.requires_reauth ? 'REAUTH REQUIRED' : 'DISCONNECTED'}
                </span>
                {acc.active && <Badge label="ACTIVE" color="#22C55E" />}
                {acc.holdings_count != null && (
                  <span style={{ color: '#64748B', fontSize: 9.5 }}>{acc.holdings_count} holdings</span>
                )}
                {editing ? (
                  <>
                    <input
                      aria-label={`Account initials for ${code}`}
                      value={editCode}
                      onChange={e => setEditCode(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 6))}
                      maxLength={6}
                      style={{ ...inp, width: 78 }}
                    />
                    <button style={SMALL_BTN} onClick={() => handleRenameAccount(acc)} disabled={busy}>Save</button>
                    <button style={SMALL_BTN} onClick={() => setEditingAccount(null)} disabled={busy}>Cancel</button>
                  </>
                ) : (
                  <>
                    <button style={SMALL_BTN} onClick={() => { setEditingAccount(acc.account_key); setEditCode(code) }} disabled={busy}>
                      Rename
                    </button>
                    <button
                      style={SMALL_BTN}
                      onClick={() => { setReconnectAccountKey(acc.account_key); setAccountCode(code); setShowForm(true) }}
                      disabled={busy}
                    >
                      Reconnect
                    </button>
                    <button
                      style={{ ...SMALL_BTN, borderColor: '#7F1D1D', color: '#F87171', background: 'rgba(239,68,68,.08)' }}
                      onClick={() => handleDisconnectAccount(acc)}
                      disabled={busy}
                    >
                      Disconnect
                    </button>
                  </>
                )}
              </div>
            )
          })}
        </div>
      )}

      {formVisible && (
        <>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <label htmlFor={`${provider}-account-code`} style={{ color: '#64748B', fontSize: 10 }}>
              Account initials
            </label>
            <input
              id={`${provider}-account-code`}
              aria-label={`${cfg.shortName} account initials`}
              data-testid={`${provider}-account-code`}
              value={accountCode}
              onChange={e => setAccountCode(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 6))}
              placeholder={providerAccounts.length ? 'e.g. PD, HUF' : 'e.g. SK (blank = MAIN)'}
              maxLength={6}
              autoComplete="off"
              disabled={!!reconnectAccountKey}
              style={{ ...inp, width: 150 }}
            />
            <span style={{ color: '#475569', fontSize: 9.5 }}>
              2-6 letters/numbers · editable later · renamed anytime
            </span>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: 8 }}>
            {cfg.fields.map(f => (
              <label key={f.key} style={{ display: 'flex', flexDirection: 'column', gap: 3, color: '#64748B', fontSize: 9.5 }}>
                {f.label}
                {f.options?.length ? (
                  <select
                    aria-label={f.label}
                    value={fieldValue(f)}
                    onChange={e => setFields(prev => ({ ...prev, [f.key]: e.target.value }))}
                    autoComplete="off"
                    style={{ background: '#0A0D14', border: '1px solid #263043', borderRadius: 4, color: '#E2E8F0', padding: '4px 8px', fontSize: 10.5, outline: 'none' }}
                  >
                    {f.options.map(opt => (
                      <option key={opt.value} value={opt.value}>{opt.label}</option>
                    ))}
                  </select>
                ) : (
                  <input
                    aria-label={f.label}
                    type={f.secret ? 'password' : 'text'}
                    value={fields[f.key] ?? ''}
                    onChange={e => setFields(prev => ({ ...prev, [f.key]: e.target.value }))}
                    placeholder={f.placeholder}
                    maxLength={f.maxLength}
                    autoComplete="off"
                    spellCheck={false}
                    style={{ background: '#0A0D14', border: '1px solid #263043', borderRadius: 4, color: '#E2E8F0', padding: '4px 8px', fontSize: 10.5, outline: 'none' }}
                  />
                )}
              </label>
            ))}
          </div>
          <div style={{ color: '#64748B', fontSize: 9, lineHeight: 1.5 }}>{cfg.hint}</div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <Btn onClick={handleConnect} disabled={busy}>
              {busy ? 'Connecting...' : (
                reconnectAccountKey
                  ? `Reconnect ${cfg.shortName}`
                  : (providerAccounts.length > 0 ? `Add another ${cfg.shortName} account` : (connected ? `Reconnect ${cfg.shortName}` : cfg.connectLabel))
              )}
            </Btn>
            {(connected || providerAccounts.length > 0) && (showForm || providerAccounts.length > 0) && (
              <Btn
                onClick={() => { setShowForm(false); setReconnectAccountKey(null); setAccountCode(''); setFields({}) }}
                disabled={busy}
                color="#64748B"
              >
                Cancel
              </Btn>
            )}
          </div>
        </>
      )}

      {connected && !showForm && providerAccounts.length === 0 && (
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <Btn onClick={() => { setShowForm(true); setReconnectAccountKey(null) }} disabled={busy} color="#64748B">
            Reconnect {cfg.shortName}
          </Btn>
          <Btn onClick={handleDisconnect} disabled={busy} color="#EF4444">
            Disconnect
          </Btn>
        </div>
      )}

      {message && (
        <div style={{ color: message.ok ? '#22C55E' : '#F59E0B', fontSize: 11 }}>{message.text}</div>
      )}
    </div>
  )
}

// ── Provider cards ───────────────────────────────────────────────────────────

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
  groww: 'Groww MCP',
  upstox: 'Upstox MCP',
  indmoney: 'INDmoney MCP',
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


// ── Top 12 Indian broking firms (alphabetical A–Z) ────────────────────────────

type TopBroker = {
  brand: string
  legal: string
  provider?: BrokerProviderId
  integration?: string
  integrationSub?: string
}

const TOP_BROKERS: TopBroker[] = [
  { brand: 'Angel One', legal: 'Angel One Ltd.', provider: 'angel-one', integration: 'SMARTAPI · READ-ONLY API', integrationSub: 'Official SmartAPI · no official MCP' },
  { brand: 'Dhan', legal: 'Raise Securities Pvt. Ltd.', provider: 'dhan', integration: 'DHAN MCP · OAUTH 2.1 PKCE' },
  { brand: 'Groww', legal: 'Groww Invest Tech Pvt. Ltd.', provider: 'groww', integration: 'GROWW MCP · OAUTH 2.1', integrationSub: 'Official hosted MCP · read-only portfolio tools' },
  { brand: 'HDFC Securities', legal: 'HDFC Securities Ltd.', provider: 'hdfc-sky', integration: 'HDFC SKY MCP · 2FA', integrationSub: 'Sky platform · separate from InvestRight API' },
  { brand: 'ICICI Securities', legal: 'ICICI Securities Ltd.', provider: 'icici-securities', integration: 'BREEZE API · READ-ONLY', integrationSub: 'Official Breeze API · no official MCP' },
  { brand: 'INDmoney', legal: 'Indstocks Pvt. Ltd.', provider: 'indmoney', integration: 'INDMONEY MCP · OAUTH 2.1', integrationSub: 'Official hosted MCP · read-only by design' },
  { brand: 'Kotak Securities', legal: 'Kotak Securities Ltd.', provider: 'kotak-neo', integration: 'KOTAK NEO MCP · QR LOGIN', integrationSub: 'Official hosted MCP · no order tools' },
  { brand: 'Motilal Oswal', legal: 'Motilal Oswal Financial Services Ltd.', provider: 'motilal-oswal', integration: 'MO MCP · LOGIN LINK', integrationSub: 'Official hosted MCP · read-only allowlist' },
  { brand: 'Paytm Money', legal: 'Paytm Money Ltd.', provider: 'paytm-money', integration: 'PAYTM OPEN API · READ-ONLY', integrationSub: 'Official Open API · no official MCP' },
  { brand: 'SBIcap Securities', legal: 'SBIcap Securities Ltd.', integration: 'CSV IMPORT ONLY', integrationSub: 'No official API/MCP published · use Portfolio → Dashboard → Open manual ledger' },
  { brand: 'Upstox', legal: 'Upstox Securities Pvt. Ltd.', provider: 'upstox', integration: 'UPSTOX MCP · OAUTH 2.1', integrationSub: 'Official hosted MCP · read-only, daily re-auth' },
  { brand: 'Zerodha', legal: 'Zerodha Broking Ltd.', provider: 'zerodha-kite', integration: 'KITE MCP v0.4.0' },
]

// ── Global Brokers (non-Indian / international / crypto-derivatives venues) ───
// Separate list so future foreign brokers (e.g. Interactive Brokers, crypto
// venues) can be added here without touching the Indian broker table.
const GLOBAL_BROKERS: TopBroker[] = [
  {
    brand: 'Delta Exchange',
    legal: 'Delta Exchange India · crypto derivatives (perpetuals, futures, options)',
    provider: 'delta-exchange',
    integration: 'DELTA API · READ-ONLY GET',
    integrationSub: 'Global broker · official REST API · no order endpoints',
  },
]

type SettingsTab = 'brokers' | 'providers' | 'ai' | 'platform' | 'notes'
type BrokerFilter = 'all' | 'connected' | 'pending' | 'not_integrated'

const SETTINGS_SECTIONS: {
  title: string
  items: { key: SettingsTab; label: string; note: string }[]
}[] = [
  {
    title: 'INTEGRATIONS',
    items: [
      { key: 'brokers', label: 'Broker Integration', note: 'Connect read-only broker accounts' },
      { key: 'providers', label: 'Market Data Providers', note: 'Capability fabric & routing' },
      { key: 'ai', label: 'AI Provider Chain', note: 'Veda model fallback order' },
    ],
  },
  {
    title: 'PLATFORM',
    items: [
      { key: 'platform', label: 'Platform & Session', note: 'Runtime, policy & security' },
      { key: 'notes', label: 'Data & Notes', note: 'Datasets, storage & diagnostics' },
    ],
  },
]
const SETTINGS_NAV_ITEMS = SETTINGS_SECTIONS.flatMap(section => section.items)

const SETTINGS_CARD: React.CSSProperties = {
  background: '#10141E', border: '1px solid #1E2332', borderRadius: 7, padding: '8px 10px',
}
const TD: React.CSSProperties = { padding: '5px 5px', borderBottom: '1px solid #182030', verticalAlign: 'middle', whiteSpace: 'nowrap' }
const SMALL_BTN: React.CSSProperties = {
  border: '1px solid #1E3A5F', color: '#60A5FA', background: 'rgba(59,130,246,.08)',
  borderRadius: 4, padding: '2px 7px', font: 'inherit', fontSize: 9.5, fontWeight: 700, cursor: 'pointer',
}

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
  const mcpConnections = brokerStatus?.mcp_connections ?? {}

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

  const [settingsTab, setSettingsTab] = useState<SettingsTab>('brokers')
  const [brokerFilter, setBrokerFilter] = useState<BrokerFilter>('all')
  const [brokerSearch, setBrokerSearch] = useState('')
  const [expandedBroker, setExpandedBroker] = useState<BrokerProviderId | null>(callbackNotice?.provider ?? null)

  const brokerRows = TOP_BROKERS.map((b, idx) => {
    const info = b.provider ? mcpConnections[b.provider] : undefined
    const connected = !!info?.connected
    const status: BrokerFilter = !b.provider ? 'not_integrated' : connected ? 'connected' : 'pending'
    return { ...b, idx: idx + 1, info, status, connected }
  })
  const connectedCount = brokerRows.filter(b => b.status === 'connected').length
  const pendingCount = brokerRows.filter(b => b.status === 'pending').length
  const notIntegratedCount = brokerRows.filter(b => b.status === 'not_integrated').length
  const matchesBrokerSearch = (b: { brand: string; legal: string; status: BrokerFilter }) => {
    if (brokerFilter !== 'all' && b.status !== brokerFilter) return false
    const q = brokerSearch.trim().toUpperCase()
    if (q && !(b.brand.toUpperCase().includes(q) || b.legal.toUpperCase().includes(q))) return false
    return true
  }
  const filteredBrokers = brokerRows.filter(matchesBrokerSearch)
  const globalBrokerRows = GLOBAL_BROKERS.map((b, idx) => {
    const info = b.provider ? mcpConnections[b.provider] : undefined
    const connected = !!info?.connected
    const status: BrokerFilter = !b.provider ? 'not_integrated' : connected ? 'connected' : 'pending'
    return { ...b, idx: idx + 1, info, status, connected }
  })
  const filteredGlobalBrokers = globalBrokerRows.filter(matchesBrokerSearch)
  const pipelineText = pipeline
    ? `${pipeline.state}${pipeline.last_run_at ? ` · last ${pipeline.last_run_at}` : ''}${pipeline.next_run_ist ? ` · next ${pipeline.next_run_ist}` : ''}`
    : '—'
  const manifestFor = (id: BrokerProviderId) => manifests.find(p => p.provider_id === id)
  const integrationInfo = (id: BrokerProviderId) => mcpConnections[id]
  const activeProviderId = brokerStatus?.mcp_active_provider ?? null
  const activeBrand = activeProviderId === 'hdfc-sky'
    ? 'HDFC Securities (via HDFC Sky)'
    : ([...TOP_BROKERS, ...GLOBAL_BROKERS].find(b => b.provider === activeProviderId)?.brand ?? brokerStatus?.broker ?? '—')
  const activeNavLabel = SETTINGS_NAV_ITEMS.find(item => item.key === settingsTab)?.label ?? 'Settings'

  return (
    <div style={{ width: '100%', maxWidth: 1480, display: 'flex', flexDirection: 'column', gap: 10 }}>
      {/* Settings hub: overview rail + section sidebar + active pane */}
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <h1 style={{ color: '#E2E8F0', fontSize: 18, fontWeight: 800, letterSpacing: 3, margin: 0 }}>SETTINGS</h1>
          <div style={{ color: '#64748B', fontSize: 10, marginTop: 3 }}>
            Workspace configuration · Broker Integration is one section alongside market data, AI providers and platform policy
          </div>
        </div>
        <span style={{ marginLeft: 'auto', paddingTop: 4, color: '#475569', fontSize: 9.5 }}>
          Secrets are never displayed · read-only broker access
        </span>
      </div>

      {/* KPI rail */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: 8 }}>
        <div style={{ ...SETTINGS_CARD, display: 'flex', alignItems: 'center', gap: 9 }}>
          <span style={{ width: 8, height: 8, borderRadius: '50%', background: aiHealthColor, boxShadow: `0 0 0 4px ${aiHealthColor}22`, flex: 'none' }} />
          <div><div style={{ color: '#64748B', fontSize: 8.5, letterSpacing: .9 }}>API STATUS</div>
            <div style={{ color: aiHealthColor, fontSize: 12.5, fontWeight: 800, marginTop: 2 }}>{aiHealthLabel}</div></div>
        </div>
        <div style={SETTINGS_CARD}><div style={{ color: '#64748B', fontSize: 8.5, letterSpacing: .9 }}>DATASETS LOADED</div>
          <div style={{ color: '#60A5FA', fontSize: 12.5, fontWeight: 800, marginTop: 2 }}>
            {healthLoading ? 'Loading...' : `${health?.datasets_loaded ?? 0} / ${health?.datasets_total ?? 0}`}
          </div></div>
        <div style={SETTINGS_CARD}><div style={{ color: '#64748B', fontSize: 8.5, letterSpacing: .9 }}>AUTHENTICATION</div>
          <div style={{ color: authColor, fontSize: 12, fontWeight: 800, marginTop: 2 }}>{authLabel}</div></div>
        <div style={SETTINGS_CARD}><div style={{ color: '#64748B', fontSize: 8.5, letterSpacing: .9 }}>BROKER COVERAGE</div>
          <div style={{ fontSize: 10.5, fontWeight: 700, marginTop: 3 }}>
            12 listed · <span style={{ color: '#22C55E' }}>{connectedCount} connected</span> ·{' '}
            <span style={{ color: '#F59E0B' }}>{pendingCount} auth pending</span> ·{' '}
            <span style={{ color: '#64748B' }}>{notIntegratedCount} CSV only</span>
          </div></div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(195px, 225px) minmax(0, 1fr)', gap: 10, alignItems: 'start' }}>
        <aside style={{ ...SETTINGS_CARD, padding: '8px 6px', display: 'flex', flexDirection: 'column', gap: 12 }}>
          {SETTINGS_SECTIONS.map(section => (
            <div key={section.title}>
              <div style={{ color: '#475569', fontSize: 8, letterSpacing: 1, fontWeight: 700, padding: '0 8px 5px' }}>
                {section.title}
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                {section.items.map(item => {
                  const active = settingsTab === item.key
                  const trailing = item.key === 'brokers'
                    ? `${connectedCount}/12`
                    : item.key === 'ai' && chatProviders
                      ? `${chatProviders.configured_count ?? 0}/${chatProviders.total_count ?? 0}`
                      : null
                  return (
                    <button
                      key={item.key}
                      data-testid={`settings-tab-${item.key}`}
                      aria-current={active ? 'page' : undefined}
                      onClick={() => setSettingsTab(item.key)}
                      style={{
                        display: 'flex', alignItems: 'center', gap: 8, width: '100%', textAlign: 'left',
                        border: '1px solid ' + (active ? '#1E3A5F' : 'transparent'),
                        borderLeft: `3px solid ${active ? '#22C55E' : 'transparent'}`,
                        background: active ? 'rgba(34,197,94,.08)' : 'transparent',
                        color: active ? '#E2E8F0' : '#94A3B8',
                        borderRadius: 4, padding: '6px 8px', font: 'inherit', fontSize: 10.5,
                        fontWeight: active ? 700 : 500, cursor: 'pointer',
                      }}
                    >
                      <span style={{ minWidth: 0, lineHeight: 1.25 }}>
                        {item.label}
                        <span style={{ display: 'block', color: active ? '#86EFAC' : '#475569', fontSize: 8.5, fontWeight: 400, marginTop: 1 }}>
                          {item.note}
                        </span>
                      </span>
                      {trailing && (
                        <span className="cf-count" style={{ marginLeft: 'auto', flexShrink: 0 }}>{trailing}</span>
                      )}
                    </button>
                  )
                })}
              </div>
            </div>
          ))}
          {(authMe?.user?.role === 'admin' || !authMe?.enabled) && (
            <div style={{ borderTop: '1px solid #182030', paddingTop: 10 }}>
              <div style={{ color: '#475569', fontSize: 8, letterSpacing: 1, fontWeight: 700, padding: '0 8px 5px' }}>
                ADMINISTRATION
              </div>
              <a
                href="/admin"
                data-testid="settings-admin-link"
                style={{ display: 'block', padding: '6px 8px', borderRadius: 4, color: '#FBBF24', fontSize: 10.5, textDecoration: 'none', fontWeight: 600 }}
              >
                Admin Console ↗
                <span style={{ display: 'block', color: '#475569', fontSize: 8.5, fontWeight: 400, marginTop: 1 }}>
                  Users, API keys, auth policy, research intake
                </span>
              </a>
            </div>
          )}
        </aside>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 9, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, color: '#475569', fontSize: 9.5, padding: '0 2px', flexWrap: 'wrap' }}>
            <span>Settings</span>
            <span>/</span>
            <span style={{ color: '#E2E8F0', fontWeight: 700 }}>{activeNavLabel}</span>
            {settingsTab === 'brokers' && (
              <span style={{ marginLeft: 'auto', color: '#64748B' }}>
                Read-only access · initials identify each account in Portfolio
              </span>
            )}
          </div>

          {settingsTab === 'brokers' && (
            <>
              <div style={{
                ...SETTINGS_CARD, padding: '8px 10px', display: 'flex', alignItems: 'center', gap: 10,
                flexWrap: 'wrap', borderColor: '#1E3A5F', background: 'rgba(59,130,246,.05)',
              }}>
                <div>
                  <div style={{ color: '#E2E8F0', fontWeight: 700, fontSize: 11 }}>Broker Integration</div>
                  <div style={{ color: '#64748B', fontSize: 9.5, marginTop: 2, lineHeight: 1.5 }}>
                    Connect one or more read-only accounts per broker · use an Incognito/Private window when adding another account
                  </div>
                </div>
                <a href="/portfolio" style={{ marginLeft: 'auto', color: '#60A5FA', fontSize: 10, textDecoration: 'none', whiteSpace: 'nowrap' }}>
                  Open Portfolio →
                </a>
              </div>
              <div style={SETTINGS_CARD}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 7, flexWrap: 'wrap' }}>
                <h2 style={{ color: '#94A3B8', fontSize: 10, letterSpacing: 1.5, margin: 0 }}>BROKER CONNECTIONS</h2>
                <span style={{ color: '#64748B', fontSize: 9 }}>All 12 firms · alphabetical A–Z</span>
                <div style={{ display: 'flex', gap: 3, marginLeft: 8 }}>
                  {([
                    ['all', `All 12`],
                    ['connected', `Connected ${connectedCount}`],
                    ['pending', `Auth pending ${pendingCount}`],
                    ['not_integrated', `CSV only ${notIntegratedCount}`],
                  ] as [BrokerFilter, string][]).map(([key, label]) => (
                    <button key={key} data-testid={`broker-filter-${key}`} onClick={() => setBrokerFilter(key)} style={{
                      border: `1px solid ${brokerFilter === key ? '#3B82F6' : '#263043'}`,
                      color: brokerFilter === key ? '#93C5FD' : '#94A3B8',
                      background: brokerFilter === key ? 'rgba(59,130,246,.12)' : 'transparent',
                      borderRadius: 4, padding: '2px 7px', font: 'inherit', fontSize: 8.5, cursor: 'pointer', fontWeight: 600,
                    }}>{label}</button>
                  ))}
                </div>
                <input aria-label="Search broker firms" value={brokerSearch} onChange={e => setBrokerSearch(e.target.value)} placeholder="Search firm / legal entity"
                  style={{ marginLeft: 'auto', background: '#0A0F18', border: '1px solid #263043', borderRadius: 4, color: '#94A3B8', font: 'inherit', fontSize: 9, padding: '3px 7px', width: 150, outline: 'none' }} />
              </div>
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
                  <thead>
                    <tr style={{ color: '#64748B', fontSize: 8.5, letterSpacing: .7 }}>
                      <th style={{ textAlign: 'left', padding: '4px 5px', width: '4%' }}>#</th>
                      <th style={{ textAlign: 'left', padding: '4px 5px', width: '33%' }}>BROKER / LEGAL ENTITY</th>
                      <th style={{ textAlign: 'left', padding: '4px 5px', width: '25%' }}>READ-ONLY INTEGRATION</th>
                      <th style={{ textAlign: 'left', padding: '4px 5px', width: '13%' }}>STATUS</th>
                      <th style={{ textAlign: 'right', padding: '4px 5px', width: '25%' }}>ACTION</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredBrokers.map(b => {
                      const open = expandedBroker === b.provider
                      return (
                        <Fragment key={b.brand}>
                          <tr data-testid={`broker-row-${b.brand}`} style={{ background: b.status === 'connected' ? 'rgba(34,197,94,.035)' : b.status === 'pending' ? 'rgba(245,158,11,.035)' : 'transparent' }}>
                            <td style={{ ...TD, color: '#475569', fontWeight: 700 }}>{b.idx}</td>
                            <td style={TD}>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
                                {b.provider && <BrokerLogo provider={b.provider} size={18} />}
                                <div style={{ color: '#E2E8F0', fontWeight: 800, fontSize: 10.5 }}>{b.brand}</div>
                              </div>
                              <div style={{ color: '#64748B', fontSize: 8.5, marginTop: 1 }}>{b.legal}</div>
                            </td>
                            <td style={TD}>
                              {b.provider
                                ? <Badge label={b.integration ?? 'READ-ONLY'} color={isApiProvider(b.provider) ? '#A78BFA' : '#60A5FA'} />
                                : <Badge label={b.integration ?? 'CSV IMPORT ONLY'} color="#64748B" />}
                              {b.integrationSub && <div style={{ color: '#64748B', fontSize: 8, marginTop: 2 }}>{b.integrationSub}</div>}
                            </td>
                            <td style={TD}>
                              {b.status === 'connected' && <Badge label={b.info?.requires_reauth ? 'REAUTH REQUIRED' : 'CONNECTED'} color={b.info?.requires_reauth ? '#F59E0B' : '#22C55E'} />}
                              {b.status === 'pending' && <Badge label={b.info?.requires_reauth ? 'REAUTH REQUIRED' : 'AUTH PENDING'} color="#F59E0B" />}
                              {b.status === 'not_integrated' && <Badge label="CSV IMPORT ONLY" color="#64748B" />}
                            </td>
                            <td style={{ ...TD, textAlign: 'right' }}>
                              {b.provider ? (
                                <button data-testid={`broker-action-${b.provider}`} onClick={() => setExpandedBroker(prev => prev === b.provider ? null : (b.provider ?? null))} style={SMALL_BTN}>
                                  {open ? 'Close' : (b.connected ? `Manage ${b.brand}` : `Connect ${b.brand}`)}
                                </button>
                              ) : (
                                <a href="/portfolio" data-testid="broker-action-csv" style={{ ...SMALL_BTN, textDecoration: 'none', display: 'inline-block' }}>Import CSV</a>
                              )}
                            </td>
                          </tr>
                          {open && b.provider && (
                            <tr>
                              <td colSpan={5} style={{ padding: '10px 12px', background: '#0A0D14', borderBottom: '1px solid #1E2332' }}>
                                {isApiProvider(b.provider) ? (
                                  <ApiConnectPanel
                                    provider={b.provider}
                                    info={integrationInfo(b.provider)}
                                    manifest={manifestFor(b.provider)}
                                    accounts={brokerStatus?.accounts ?? []}
                                  />
                                ) : (
                                  <McpConnectPanel
                                    provider={b.provider}
                                    info={integrationInfo(b.provider)}
                                    manifest={manifestFor(b.provider)}
                                    initialNotice={callbackNotice?.provider === b.provider ? callbackNotice : null}
                                    accounts={brokerStatus?.accounts ?? []}
                                  />
                                )}
                              </td>
                            </tr>
                          )}
                        </Fragment>
                      )
                    })}
                    {filteredBrokers.length === 0 && (
                      <tr><td colSpan={5} style={{ ...TD, color: '#64748B', textAlign: 'center', padding: 14 }}>No firms match this filter.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
              <div style={{ display: 'flex', gap: 10, marginTop: 6, paddingTop: 6, borderTop: '1px solid #182030', color: '#64748B', fontSize: 8.5, flexWrap: 'wrap' }}>
                <span><b style={{ color: '#94A3B8' }}>{connectedCount} connected</b> · {brokerStatus?.holdings_count ?? 0} holdings · last sync {brokerStatus?.last_synced ?? '—'}</span>
                <span style={{ marginLeft: 'auto' }}>Official read-only MCP (8) + official read-only Open API (3) · SBIcap CSV only · no community wrappers · HDFC Sky MCP separate from InvestRight API</span>
              </div>
              </div>

              {/* ── Global Brokers (international / crypto-derivatives venues) ── */}
              <div style={SETTINGS_CARD} data-testid="global-brokers-section">
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 7, flexWrap: 'wrap' }}>
                  <h2 style={{ color: '#94A3B8', fontSize: 10, letterSpacing: 1.5, margin: 0 }}>GLOBAL BROKERS</h2>
                  <span style={{ color: '#64748B', fontSize: 9 }}>International / crypto-derivatives venues · separate from Indian broking firms</span>
                </div>
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
                    <thead>
                      <tr style={{ color: '#64748B', fontSize: 8.5, letterSpacing: .7 }}>
                        <th style={{ textAlign: 'left', padding: '4px 5px', width: '4%' }}>#</th>
                        <th style={{ textAlign: 'left', padding: '4px 5px', width: '33%' }}>GLOBAL BROKER / VENUE</th>
                        <th style={{ textAlign: 'left', padding: '4px 5px', width: '25%' }}>READ-ONLY INTEGRATION</th>
                        <th style={{ textAlign: 'left', padding: '4px 5px', width: '13%' }}>STATUS</th>
                        <th style={{ textAlign: 'right', padding: '4px 5px', width: '25%' }}>ACTION</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredGlobalBrokers.map(b => {
                        const open = expandedBroker === b.provider
                        return (
                          <Fragment key={b.brand}>
                            <tr data-testid={`global-broker-row-${b.brand}`} style={{ background: b.status === 'connected' ? 'rgba(34,197,94,.035)' : 'transparent' }}>
                              <td style={{ ...TD, color: '#475569', fontWeight: 700 }}>{b.idx}</td>
                              <td style={TD}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
                                  {b.provider && <BrokerLogo provider={b.provider} size={18} />}
                                  <div style={{ color: '#E2E8F0', fontWeight: 800, fontSize: 10.5 }}>{b.brand}</div>
                                </div>
                                <div style={{ color: '#64748B', fontSize: 8.5, marginTop: 1 }}>{b.legal}</div>
                              </td>
                              <td style={TD}>
                                {b.provider
                                  ? <Badge label={b.integration ?? 'READ-ONLY'} color="#F59E0B" />
                                  : <Badge label={b.integration ?? 'CSV IMPORT ONLY'} color="#64748B" />}
                                {b.integrationSub && <div style={{ color: '#64748B', fontSize: 8, marginTop: 2 }}>{b.integrationSub}</div>}
                              </td>
                              <td style={TD}>
                                {b.status === 'connected' && <Badge label={b.info?.requires_reauth ? 'REAUTH REQUIRED' : 'CONNECTED'} color={b.info?.requires_reauth ? '#F59E0B' : '#22C55E'} />}
                                {b.status === 'pending' && <Badge label={b.info?.requires_reauth ? 'REAUTH REQUIRED' : 'NOT CONNECTED'} color="#64748B" />}
                                {b.status === 'not_integrated' && <Badge label="CSV IMPORT ONLY" color="#64748B" />}
                              </td>
                              <td style={{ ...TD, textAlign: 'right' }}>
                                {b.provider ? (
                                  <button data-testid={`global-broker-action-${b.provider}`} onClick={() => setExpandedBroker(prev => prev === b.provider ? null : (b.provider ?? null))} style={SMALL_BTN}>
                                    {open ? 'Close' : (b.connected ? `Manage ${b.brand}` : `Connect ${b.brand}`)}
                                  </button>
                                ) : (
                                  <span style={{ color: '#64748B', fontSize: 9 }}>—</span>
                                )}
                              </td>
                            </tr>
                            {open && b.provider && (
                              <tr>
                                <td colSpan={5} style={{ padding: '10px 12px', background: '#0A0D14', borderBottom: '1px solid #1E2332' }}>
                                  {isApiProvider(b.provider) ? (
                                    <ApiConnectPanel
                                      provider={b.provider}
                                      info={integrationInfo(b.provider)}
                                      manifest={manifestFor(b.provider)}
                                      accounts={brokerStatus?.accounts ?? []}
                                    />
                                  ) : (
                                    <McpConnectPanel
                                      provider={b.provider}
                                      info={integrationInfo(b.provider)}
                                      manifest={manifestFor(b.provider)}
                                      accounts={brokerStatus?.accounts ?? []}
                                    />
                                  )}
                                </td>
                              </tr>
                            )}
                          </Fragment>
                        )
                      })}
                      {filteredGlobalBrokers.length === 0 && (
                        <tr><td colSpan={5} style={{ ...TD, color: '#64748B', textAlign: 'center', padding: 14 }}>No global brokers match this filter.</td></tr>
                      )}
                    </tbody>
                  </table>
                </div>
                <div style={{ display: 'flex', gap: 10, marginTop: 6, paddingTop: 6, borderTop: '1px solid #182030', color: '#64748B', fontSize: 8.5, flexWrap: 'wrap' }}>
                  <span>Extensible section for future foreign / international brokers</span>
                  <span style={{ marginLeft: 'auto' }}>Read-only signed GET endpoints only · no trading / order placement</span>
                </div>
              </div>
            </>
          )}

      {settingsTab === 'providers' && (
        <>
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
          <div style={{ ...CARD, padding: '12px 14px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
              <span style={{ color: '#E2E8F0', fontWeight: 700, fontSize: 12 }}>CSV / File Import</span>
              <Badge label="ALWAYS ON" color="#22C55E" />
            </div>
            <div style={{ color: '#64748B', fontSize: 10.5 }}>
              No broker API? Import holdings and trades CSV files from any broker export via{' '}
              <a href="/portfolio" style={{ color: '#60A5FA' }}>Portfolio → Dashboard → Open manual ledger</a>.
              {manifests.some(p => p.provider_id === 'csv-import')
                ? ' CSV import is registered in the provider fabric.'
                : ' Supported via platform file import.'}
            </div>
          </div>
        </>
      )}

      {settingsTab === 'ai' && (
        <>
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
        </>
      )}

      {settingsTab === 'platform' && (
        <>
        {/* Platform & policy */}
        <div style={{ ...SETTINGS_CARD, maxWidth: 920 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 7 }}>
            <h2 style={{ color: '#94A3B8', fontSize: 10, letterSpacing: 1.5, margin: 0 }}>PLATFORM &amp; SESSION</h2>
            <span style={{ marginLeft: 'auto', color: '#64748B', fontSize: 9 }}>local / dev</span>
          </div>
          <div style={{ borderTop: '1px solid #182030' }}>
            {[
              ['API transport', '/api · axios · Bearer when enabled'],
              ['Data pipeline', pipelineText],
              ['Alert delivery', 'Env-managed · Telegram bot'],
              ['Secrets', 'never exposed via API'],
              ['Data vault', 'encrypted · gitignored'],
              ['Active display', activeBrand],
            ].map(([k, v]) => (
              <div key={k} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, padding: '5px 2px', borderBottom: '1px solid #182030', fontSize: 10 }}>
                <span style={{ color: '#64748B', flexShrink: 0 }}>{k}</span>
                <span style={{ color: '#CBD5E1', fontWeight: 600, textAlign: 'right', wordBreak: 'break-word' }}>{v}</span>
              </div>
            ))}
          </div>
          <div style={{ marginTop: 8, border: '1px solid #1E293B', background: '#0C111A', borderRadius: 6, padding: '7px 9px' }}>
            <div style={{ color: '#94A3B8', fontWeight: 700, letterSpacing: 1, fontSize: 8.5, marginBottom: 5 }}>READ-ONLY &amp; DATA POLICY</div>
            <p style={{ margin: '0 0 4px', color: '#64748B', fontSize: 9.5, lineHeight: 1.5 }}>
              <b style={{ color: '#94A3B8' }}>ORDER_EXECUTE is prohibited</b> — broker connections are read-only; trading, modification, cancellation and alert-creation tools are blocked at provider level.
            </p>
            <p style={{ margin: '0 0 4px', color: '#64748B', fontSize: 9.5, lineHeight: 1.5 }}>
              <b style={{ color: '#94A3B8' }}>Raw data is immutable.</b> Tokens and session IDs are encrypted at rest and never returned by status APIs.
            </p>
            <p style={{ margin: 0, color: '#64748B', fontSize: 9.5, lineHeight: 1.5 }}>
              <b style={{ color: '#94A3B8' }}>Pre-plot checkpoints</b> gate plotted layers. Failed checks hide the affected view instead of showing stale numbers.
            </p>
          </div>
          <div style={{ marginTop: 8, border: '1px solid #1E3A5F', background: 'rgba(59,130,246,.06)', borderRadius: 6, padding: '7px 9px', color: '#8FA6C4', fontSize: 9, lineHeight: 1.5 }}>
            <b style={{ color: '#93C5FD' }}>Integration rule:</b> official read-only sources only — 8 official hosted MCPs (Dhan, Zerodha Kite, HDFC Sky, Groww, Upstox, INDmoney, Kotak Neo, Motilal Oswal) and 3 official read-only Open APIs where no official MCP exists (Angel One SmartAPI, ICICI Securities Breeze, Paytm Money Open API). <b style={{ color: '#F59E0B' }}>Global Brokers</b> is a separate section for international / crypto-derivatives venues: Delta Exchange India is connected via its official REST API with signed read-only GET requests. HDFC Sky MCP is separate from HDFC Securities InvestRight. SBIcap Securities publishes no public API/MCP, so it stays CSV import only. No community wrappers; order/alert tools are always blocked.
          </div>
        </div>
        </>
      )}

      {settingsTab === 'notes' && (
        <>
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
        </>
      )}
        </div>
      </div>
    </div>
  )
}
