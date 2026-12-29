import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SettingsPage } from '../pages/SettingsPage'

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  delete: vi.fn(),
}))
const fetchHealthMock = vi.hoisted(() => vi.fn())
const getApiErrorDetailMock = vi.hoisted(
  () => vi.fn((_err: unknown, fallback: string) => fallback),
)

vi.mock('../api/client', () => ({
  api: apiMock,
  fetchHealth: fetchHealthMock,
  getApiErrorDetail: getApiErrorDetailMock,
}))

const PROVIDERS = [
  {
    provider_id: 'dhan',
    display_name: 'DhanHQ',
    provider_type: 'BROKER',
    source_authority: 'DhanHQ API / MCP',
    licensing_state: 'PROVIDER_REVIEWED',
    capabilities: ['HOLDINGS', 'LIVE_LTP', 'LIVE_QUOTE'],
    limitations: ['Data API entitlement may be required.', 'Read-only MCP uses OAuth PKCE; trading/alerts tools are blocked by FII.'],
    auth_modes: ['ACCESS_TOKEN', 'MCP_OAUTH_PKCE'],
    documentation_url: 'https://dhanhq.co/docs/v2/',
  },
  {
    provider_id: 'hdfc-sky',
    display_name: 'HDFC Sky (MCP / Open API)',
    provider_type: 'BROKER',
    source_authority: 'HDFC Sky MCP + Open API',
    licensing_state: 'PROVIDER_REVIEWED',
    capabilities: ['INTRADAY_HISTORY', 'LIVE_LTP', 'HOLDINGS', 'POSITIONS', 'FUNDS', 'ORDER_HISTORY'],
    limitations: ['Official HDFC Sky MCP requires interactive login + 2FA via its Login tool; sessions must be re-authenticated when expired.'],
    auth_modes: ['MCP_LOGIN_2FA', 'REDIRECT_REQUEST_TOKEN'],
    documentation_url: 'https://developer.hdfcsky.com/',
  },
  {
    provider_id: 'zerodha-kite',
    display_name: 'Zerodha Kite (Connect / MCP)',
    provider_type: 'BROKER',
    source_authority: 'Kite Connect API / Kite MCP',
    licensing_state: 'PROVIDER_REVIEWED',
    capabilities: ['HOLDINGS', 'POSITIONS', 'FUNDS', 'TRADES', 'ORDER_HISTORY'],
    limitations: [
      'Read-only Kite MCP uses OAuth 2.1 PKCE; order/GTT/alert mutations are blocked by FII. Sessions expire and require reconnect.',
      'Execution is intentionally disabled by FII.',
    ],
    auth_modes: ['REDIRECT_REQUEST_TOKEN', 'MCP_OAUTH_PKCE'],
    documentation_url: 'https://mcp.kite.trade/reference/tools/',
  },
  {
    provider_id: 'local-governed',
    display_name: 'FII governed local stores',
    provider_type: 'LOCAL_GOVERNED',
    source_authority: 'Internal governed data',
    licensing_state: 'INTERNAL',
    capabilities: ['EOD_EQUITY_HISTORY', 'EOD_FNO_HISTORY', 'PORTFOLIO_IMPORT'],
    limitations: [],
  },
  {
    provider_id: 'csv-import',
    display_name: 'Broker CSV import',
    provider_type: 'FILE_IMPORT',
    source_authority: 'User-provided broker export',
    licensing_state: 'USER_PROVIDED',
    capabilities: ['PORTFOLIO_IMPORT'],
    limitations: [],
  },
]

const CHAT_PROVIDERS = {
  providers: [
    { priority: 1, name: 'OpenCodeGo', model: 'deepseek-v4.1-flash', env_var: 'OPENCODE_API_KEY', configured: true, base_url: 'https://opencode.ai/inference/go/openai/v1', auth: 'oauth_token_or_api_key' },
    { priority: 2, name: 'Nvidia', model: 'nvidia/nemotron-3.5-lightning-30b-a3b', env_var: 'NVIDIA_API_KEY', configured: true, base_url: 'https://integrate.api.nvidia.com/v1', auth: 'api_key' },
    { priority: 3, name: 'Groq', model: 'llama-3.3-70b-versatile', env_var: 'GROQ_API_KEY', configured: false, base_url: 'https://api.groq.com/openai/v1', auth: 'api_key' },
  ],
  configured_count: 2,
  total_count: 3,
  primary: 'OpenCodeGo',
}

const DISCONNECTED_MCP = {
  dhan: {
    provider: 'dhan', display_name: 'Dhan MCP', connected: false,
    requires_reauth: false, connected_at: null, validated_at: null, mode: 'mcp', active: false, last_error: null,
  },
  'hdfc-sky': {
    provider: 'hdfc-sky', display_name: 'HDFC Sky MCP', connected: false,
    requires_reauth: false, connected_at: null, validated_at: null, mode: 'mcp', active: false, last_error: null,
  },
  'zerodha-kite': {
    provider: 'zerodha-kite', display_name: 'Zerodha Kite MCP', connected: false,
    requires_reauth: false, connected_at: null, validated_at: null, mode: 'mcp', active: false, last_error: null,
  },
  groww: {
    provider: 'groww', display_name: 'Groww MCP', connected: false,
    requires_reauth: false, connected_at: null, validated_at: null, mode: 'mcp', active: false, last_error: null,
  },
  upstox: {
    provider: 'upstox', display_name: 'Upstox MCP', connected: false,
    requires_reauth: false, connected_at: null, validated_at: null, mode: 'mcp', active: false, last_error: null,
  },
  indmoney: {
    provider: 'indmoney', display_name: 'INDmoney MCP', connected: false,
    requires_reauth: false, connected_at: null, validated_at: null, mode: 'mcp', active: false, last_error: null,
  },
  'kotak-neo': {
    provider: 'kotak-neo', display_name: 'Kotak Neo MCP', connected: false,
    requires_reauth: false, connected_at: null, validated_at: null, mode: 'mcp', active: false, last_error: null,
  },
  'motilal-oswal': {
    provider: 'motilal-oswal', display_name: 'Motilal Oswal MCP', connected: false,
    requires_reauth: false, connected_at: null, validated_at: null, mode: 'mcp', active: false, last_error: null,
  },
  'angel-one': {
    provider: 'angel-one', display_name: 'Angel One SmartAPI', connected: false,
    requires_reauth: false, connected_at: null, validated_at: null, mode: 'official_api', active: false, last_error: null,
  },
  'icici-securities': {
    provider: 'icici-securities', display_name: 'ICICI Securities Breeze', connected: false,
    requires_reauth: false, connected_at: null, validated_at: null, mode: 'official_api', active: false, last_error: null,
  },
  'paytm-money': {
    provider: 'paytm-money', display_name: 'Paytm Money Open API', connected: false,
    requires_reauth: false, connected_at: null, validated_at: null, mode: 'official_api', active: false, last_error: null,
  },
  'delta-exchange': {
    provider: 'delta-exchange', display_name: 'Delta Exchange India API', connected: false,
    requires_reauth: false, connected_at: null, validated_at: null, mode: 'official_api', active: false, last_error: null,
  },
}

function mockApi(options: { brokerStatus?: Record<string, unknown>; verifyConnected?: boolean } = {}) {
  fetchHealthMock.mockResolvedValue({ status: 'ok', datasets_loaded: 41, datasets_total: 43 })
  apiMock.get.mockImplementation((url: string) => {
    switch (url) {
      case '/broker/status':
        return Promise.resolve({
          data: {
            connected: false, broker: null, client_id: null, credentials_set_at: null,
            holdings_count: 0, last_synced: null, connection_mode: null,
            mcp_active_provider: null, mcp_connections: DISCONNECTED_MCP,
            ...(options.brokerStatus ?? {}),
          },
        })
      case '/broker/providers':
        return Promise.resolve({
          data: {
            providers: PROVIDERS,
            connections: [],
            execution: { enabled: false, reason: 'ORDER_EXECUTE is prohibited by the current platform scope.' },
          },
        })
      case '/chat/providers':
        return Promise.resolve({ data: CHAT_PROVIDERS })
      case '/chat/capabilities':
        return Promise.resolve({
          data: {
            research_enabled: true, research_provider_available: true, research_runtime_ready: true,
            default_research_provider: 'ddgs', attachments_enabled: true, voice_enabled: true,
            mcp_enabled: false, mcp_server_names: [], policy_version: '2026-08-20',
          },
        })
      case '/auth/me':
        return Promise.resolve({ data: { enabled: false, user: null } })
      case '/pipeline/status':
        return Promise.resolve({
          data: { state: 'DONE', last_run_at: '2026-12-25 00:33:45 IST', next_run_ist: '2026-12-25 18:00 IST' },
        })
      default:
        return Promise.reject(new Error(`unexpected GET ${url}`))
    }
  })
  apiMock.post.mockImplementation((url: string) => {
    if (url === '/broker/providers/resolve') {
      return Promise.resolve({
        data: {
          capability: 'LIVE_LTP', selected_provider: null,
          reason: 'AUTHORIZED_LIVE_PROVIDER_REQUIRED',
          freshness_expectation: 'LIVE',
          limitations: ['No provider satisfied capability, authentication, entitlement and health policy.'],
        },
      })
    }
    if (url === '/broker/mcp/dhan/connect') {
      return Promise.resolve({
        data: {
          provider: 'dhan', connected: false, mode: 'oauth',
          auth_url: 'https://mcp.dhan.co/authorize?client_id=test-client&state=test-state',
          expires_in: 900,
          message: 'Open the Dhan OAuth page, finish login/consent, then return here.',
        },
      })
    }
    if (url === '/broker/mcp/zerodha-kite/connect') {
      return Promise.resolve({
        data: {
          provider: 'zerodha-kite', connected: false, mode: 'oauth',
          auth_url: 'https://mcp.kite.trade/authorize?client_id=kite-client&state=kite-state',
          expires_in: 900,
          message: 'Open the Zerodha Kite OAuth page, finish consent and Kite login, then return here.',
        },
      })
    }
    if (url === '/broker/mcp/hdfc-sky/connect') {
      return Promise.resolve({
        data: {
          provider: 'hdfc-sky', connected: false, mode: 'login_link',
          auth_url: 'https://developer.hdfcsky.com/oapi/v1/login?api_key=pubkey&token_id=tok123',
          expires_in: 900,
          message: 'Open the HDFC Sky login link, complete 2FA, then click Verify login.',
        },
      })
    }
    if (url === '/broker/mcp/hdfc-sky/verify') {
      return Promise.resolve({
        data: options.verifyConnected
          ? { provider: 'hdfc-sky', connected: true, holdings_count: 2 }
          : { provider: 'hdfc-sky', connected: false, pending: true, message: 'Waiting for HDFC Sky login to complete.' },
      })
    }
    if (url === '/broker/mcp/groww/connect') {
      return Promise.resolve({
        data: {
          provider: 'groww', connected: false, mode: 'oauth',
          auth_url: 'https://groww.in/oauth/authorize?client_id=groww-client&state=groww-state',
          expires_in: 900,
          message: 'Open the Groww OAuth page, finish login/consent, then return here.',
        },
      })
    }
    if (url === '/broker/mcp/upstox/connect') {
      return Promise.resolve({
        data: {
          provider: 'upstox', connected: false, mode: 'oauth',
          auth_url: 'https://mcp.upstox.com/authorize?client_id=up-client&state=up-state',
          expires_in: 900,
          message: 'Open the Upstox OAuth page, finish login/consent, then return here.',
        },
      })
    }
    if (url === '/broker/mcp/indmoney/connect') {
      return Promise.resolve({
        data: {
          provider: 'indmoney', connected: false, mode: 'oauth',
          auth_url: 'https://mcp.indmoney.com/authorize?client_id=ind-client&state=ind-state',
          expires_in: 900,
          message: 'Open the INDmoney OAuth page, finish sign-in/consent, then return here.',
        },
      })
    }
    if (url === '/broker/mcp/kotak-neo/connect') {
      return Promise.resolve({
        data: {
          provider: 'kotak-neo', connected: false, mode: 'login_link',
          auth_url: 'https://neo.kotaksecurities.com/web/login?token=kotak-token',
          expires_in: 900,
          message: 'Open the Kotak Neo login link, scan the QR, then click Verify login.',
        },
      })
    }
    if (url === '/broker/mcp/kotak-neo/verify') {
      return Promise.resolve({
        data: options.verifyConnected
          ? { provider: 'kotak-neo', connected: true, holdings_count: 2 }
          : { provider: 'kotak-neo', connected: false, pending: true, message: 'Waiting for Kotak Neo QR login.' },
      })
    }
    if (url === '/broker/mcp/motilal-oswal/connect') {
      return Promise.resolve({
        data: {
          provider: 'motilal-oswal', connected: false, mode: 'login_link',
          auth_url: 'https://invest.motilaloswal.com/openapi/login?session=mo-session',
          expires_in: 900,
          message: 'Open the Motilal Oswal login link, finish login, then click Verify login.',
        },
      })
    }
    if (url === '/broker/mcp/motilal-oswal/verify') {
      return Promise.resolve({
        data: options.verifyConnected
          ? { provider: 'motilal-oswal', connected: true, holdings_count: 2 }
          : { provider: 'motilal-oswal', connected: false, pending: true, message: 'Waiting for Motilal Oswal login.' },
      })
    }
    if (url.startsWith('/broker/official-api/') && url.endsWith('/connect')) {
      const provider = url.split('/')[3]
      return Promise.resolve({
        data: { provider, connected: true, holdings_count: 2, mode: 'official_api' },
      })
    }
    return Promise.reject(new Error(`unexpected POST ${url}`))
  })
  apiMock.patch.mockImplementation((url: string) => {
    if (startswith(url, '/broker/accounts/')) return Promise.resolve({ data: { status: 'UPDATED' } })
    return Promise.reject(new Error(`unexpected PATCH ${url}`))
  })
  apiMock.delete.mockImplementation((url: string) => {
    if (startswith(url, '/broker/accounts/')) return Promise.resolve({ data: { status: 'DISCONNECTED' } })
    if (startswith(url, '/broker/mcp/')) return Promise.resolve({ data: { status: 'DISCONNECTED' } })
    if (startswith(url, '/broker/official-api/')) return Promise.resolve({ data: { status: 'DISCONNECTED' } })
    return Promise.reject(new Error(`unexpected DELETE ${url}`))
  })
}

function startswith(value: string, prefix: string): boolean {
  return value.startsWith(prefix)
}

function renderSettings() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <SettingsPage />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState({}, '', '/settings')
  vi.spyOn(window, 'open').mockImplementation(() => null)
  mockApi()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('SettingsPage functional revamp', () => {
  it('renders live platform status, top-12 broker catalog, AI provider chain and provider fabric', async () => {
    renderSettings()

    // Settings hub: sidebar groups sections, with Broker Integration as the default section.
    expect(await screen.findByText('41 / 43')).toBeInTheDocument()
    expect(screen.getByText('DISABLED (local/dev)')).toBeInTheDocument()
    expect(screen.getByTestId('settings-tab-brokers')).toHaveAttribute('aria-current', 'page')
    expect(screen.getByTestId('settings-tab-brokers').textContent).toContain('Broker Integration')
    expect(screen.getByTestId('settings-tab-providers').textContent).toContain('Market Data Providers')
    expect(screen.getByTestId('settings-tab-ai').textContent).toContain('AI Provider Chain')
    expect(screen.getByTestId('settings-tab-platform').textContent).toContain('Platform & Session')
    expect(screen.getByTestId('settings-tab-notes').textContent).toContain('Data & Notes')
    expect(screen.getByTestId('settings-admin-link')).toHaveAttribute('href', '/admin')
    expect(screen.getByText('SETTINGS')).toBeInTheDocument()

    const rows = await screen.findAllByTestId(/^broker-row-/)
    expect(rows.map(r => r.getAttribute('data-testid'))).toEqual([
      'broker-row-Angel One', 'broker-row-Dhan', 'broker-row-Groww', 'broker-row-HDFC Securities',
      'broker-row-ICICI Securities', 'broker-row-INDmoney', 'broker-row-Kotak Securities',
      'broker-row-Motilal Oswal', 'broker-row-Paytm Money', 'broker-row-SBIcap Securities',
      'broker-row-Upstox', 'broker-row-Zerodha',
    ])
    expect(screen.getByText('HDFC Securities Ltd.')).toBeInTheDocument()
    expect(screen.getByText('Raise Securities Pvt. Ltd.')).toBeInTheDocument()
    expect(screen.queryByText(/clients/i)).not.toBeInTheDocument()
    expect(screen.getByText('Sky platform · separate from InvestRight API')).toBeInTheDocument()
    // All 12 firms are integrated: 8 official MCPs, 3 official Open APIs, and SBIcap CSV-only.
    for (const label of [
      'GROWW MCP · OAUTH 2.1', 'UPSTOX MCP · OAUTH 2.1', 'INDMONEY MCP · OAUTH 2.1',
      'KOTAK NEO MCP · QR LOGIN', 'MO MCP · LOGIN LINK',
      'SMARTAPI · READ-ONLY API', 'BREEZE API · READ-ONLY', 'PAYTM OPEN API · READ-ONLY',
    ]) {
      expect(screen.getByText(label)).toBeInTheDocument()
    }
    const sbicapRow = screen.getByTestId('broker-row-SBIcap Securities')
    expect(sbicapRow.textContent).toContain('CSV IMPORT ONLY')
    expect(sbicapRow.textContent).toContain('No official API/MCP published')
    expect(screen.getByTestId('broker-action-csv')).toHaveAttribute('href', '/portfolio')
    expect(screen.queryByText('NO OFFICIAL MCP')).not.toBeInTheDocument()
    // Connectable rows expose connect actions for every integrated firm.
    for (const provider of [
      'groww', 'upstox', 'indmoney', 'kotak-neo', 'motilal-oswal',
      'angel-one', 'icici-securities', 'paytm-money',
    ]) {
      expect(screen.getByTestId(`broker-action-${provider}`)).toBeInTheDocument()
    }

    // Supported brokers expand their existing MCP connect panels on demand.
    fireEvent.click(screen.getByTestId('broker-action-dhan'))
    expect(screen.getByRole('button', { name: 'Connect with Dhan MCP' })).toBeInTheDocument()
    fireEvent.click(screen.getByTestId('broker-action-dhan'))
    fireEvent.click(screen.getByTestId('broker-action-zerodha-kite'))
    expect(screen.getByRole('button', { name: 'Connect with Zerodha Kite MCP' })).toBeInTheDocument()
    fireEvent.click(screen.getByTestId('broker-action-zerodha-kite'))
    fireEvent.click(screen.getByTestId('broker-action-hdfc-sky'))
    expect(screen.getByRole('button', { name: 'Connect with HDFC Sky MCP' })).toBeInTheDocument()

    // Platform & Session moved out of Broker Integration into its own settings section.
    fireEvent.click(screen.getByTestId('settings-tab-platform'))
    expect(screen.getByText('PLATFORM & SESSION')).toBeInTheDocument()
    expect(screen.getByText(/DONE · last 2026-12-25 00:33:45 IST · next 2026-12-25 18:00 IST/)).toBeInTheDocument()
    expect(screen.getByText(/ORDER_EXECUTE is prohibited/)).toBeInTheDocument()
    expect(screen.queryByTestId('broker-row-Dhan')).not.toBeInTheDocument()

    // Provider fabric tab keeps its existing resolve UI.
    fireEvent.click(screen.getByTestId('settings-tab-providers'))
    expect(screen.getByText('DhanHQ')).toBeInTheDocument()
    expect(screen.getAllByText('HDFC Sky (MCP / Open API)').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Zerodha Kite (Connect / MCP)').length).toBeGreaterThan(0)
    expect(screen.queryByText('MANIFEST ONLY')).not.toBeInTheDocument()
    expect(screen.getAllByText(/ORDER_EXECUTE is prohibited by the current platform scope/).length).toBeGreaterThan(0)

    // AI provider chain tab.
    fireEvent.click(screen.getByTestId('settings-tab-ai'))
    expect((await screen.findAllByText('OpenCodeGo')).length).toBeGreaterThan(0)
    expect(screen.getByText('deepseek-v4.1-flash')).toBeInTheDocument()
    expect(screen.getByText('Nvidia')).toBeInTheDocument()
    expect(screen.getByText('nvidia/nemotron-3.5-lightning-30b-a3b')).toBeInTheDocument()
    expect(screen.getByText(/2 of 3 providers configured/)).toBeInTheDocument()
    expect(screen.getByText('RESEARCH READY')).toBeInTheDocument()
    expect(screen.getByText('MCP DISABLED')).toBeInTheDocument()

    // Legacy token inputs and old hardcoded settings content are gone.
    expect(screen.queryByLabelText('Dhan client ID')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Dhan access token')).not.toBeInTheDocument()
    expect(screen.queryByText(/Groq llama-3.3-70b-versatile/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Anthropic API/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/localhost:8001/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/100,000 tokens/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/10 alert types/i)).not.toBeInTheDocument()
  }, 20000)

  it('resolves a market-data capability through the provider fabric', async () => {
    renderSettings()
    fireEvent.click(screen.getByTestId('settings-tab-providers'))
    await screen.findByText('DhanHQ')

    fireEvent.click(screen.getByRole('button', { name: 'Resolve' }))

    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/providers/resolve', { capability: 'LIVE_LTP' })
    })
    expect(await screen.findByText(/AUTHORIZED_LIVE_PROVIDER_REQUIRED/)).toBeInTheDocument()
    expect(screen.getByText('No eligible provider')).toBeInTheDocument()
  })

  it('starts the Dhan MCP OAuth flow and opens the authorization page', async () => {
    renderSettings()
    fireEvent.click(screen.getByTestId('broker-action-dhan'))

    fireEvent.click(screen.getByRole('button', { name: 'Connect with Dhan MCP' }))

    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/mcp/dhan/connect', undefined, { params: undefined })
    })
    expect(window.open).toHaveBeenCalledWith(
      'https://mcp.dhan.co/authorize?client_id=test-client&state=test-state',
      '_blank',
      'noopener,noreferrer',
    )
    expect(await screen.findByText(/Open the Dhan OAuth page/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Reopen login page' })).toHaveAttribute(
      'href',
      'https://mcp.dhan.co/authorize?client_id=test-client&state=test-state',
    )
  })

  it('starts the Zerodha Kite MCP OAuth flow and opens the authorization page', async () => {
    renderSettings()
    fireEvent.click(screen.getByTestId('broker-action-zerodha-kite'))

    fireEvent.click(screen.getByRole('button', { name: 'Connect with Zerodha Kite MCP' }))

    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/mcp/zerodha-kite/connect', undefined, { params: undefined })
    })
    expect(window.open).toHaveBeenCalledWith(
      'https://mcp.kite.trade/authorize?client_id=kite-client&state=kite-state',
      '_blank',
      'noopener,noreferrer',
    )
    expect(await screen.findByText(/Open the Zerodha Kite OAuth page/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Reopen login page' })).toHaveAttribute(
      'href',
      'https://mcp.kite.trade/authorize?client_id=kite-client&state=kite-state',
    )
  })

  it('shows the Zerodha Kite OAuth callback result from the URL query', async () => {
    window.history.replaceState({}, '', '/settings?broker=zerodha-kite&mcp=error&reason=mcp_state_invalid')
    renderSettings()

    expect(await screen.findByText('Zerodha Kite MCP connection failed (mcp state invalid).')).toBeInTheDocument()
  })

  it('starts HDFC Sky MCP login, opens the 2FA page and verifies the session', async () => {
    mockApi({ verifyConnected: true })
    vi.clearAllMocks()
    vi.spyOn(window, 'open').mockImplementation(() => null)
    renderSettings()
    fireEvent.click(screen.getByTestId('broker-action-hdfc-sky'))

    fireEvent.click(screen.getByRole('button', { name: 'Connect with HDFC Sky MCP' }))

    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/mcp/hdfc-sky/connect', undefined, { params: undefined })
    })
    expect(window.open).toHaveBeenCalledWith(
      'https://developer.hdfcsky.com/oapi/v1/login?api_key=pubkey&token_id=tok123',
      '_blank',
      'noopener,noreferrer',
    )
    const verifyBtn = await screen.findByRole('button', { name: 'Verify login' })
    fireEvent.click(verifyBtn)

    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/mcp/hdfc-sky/verify')
    })
    expect(await screen.findByText('HDFC Sky MCP connected · 2 holdings.')).toBeInTheDocument()
  })

  it('shows the Dhan OAuth callback result from the URL query', async () => {
    window.history.replaceState({}, '', '/settings?broker=dhan&mcp=connected')
    renderSettings()

    expect(await screen.findByText('Dhan MCP connected.')).toBeInTheDocument()
  })

  it('starts the Groww OAuth flow and shows the Groww connect panel', async () => {
    renderSettings()
    fireEvent.click(screen.getByTestId('broker-action-groww'))
    fireEvent.click(screen.getByRole('button', { name: 'Connect with Groww MCP' }))

    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/mcp/groww/connect', undefined, { params: undefined })
    })
    expect(window.open).toHaveBeenCalledWith(
      'https://groww.in/oauth/authorize?client_id=groww-client&state=groww-state',
      '_blank',
      'noopener,noreferrer',
    )
    expect(await screen.findByText(/Open the Groww OAuth page/)).toBeInTheDocument()
    expect(screen.getByText(/Only discovered read-only portfolio tools are called/)).toBeInTheDocument()
  })

  it('starts Upstox and INDmoney OAuth flows with read-only descriptions', async () => {
    renderSettings()
    fireEvent.click(screen.getByTestId('broker-action-upstox'))
    fireEvent.click(screen.getByRole('button', { name: 'Connect with Upstox MCP' }))
    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/mcp/upstox/connect', undefined, { params: undefined })
    })
    expect(window.open).toHaveBeenCalledWith(
      'https://mcp.upstox.com/authorize?client_id=up-client&state=up-state', '_blank', 'noopener,noreferrer',
    )
    expect(await screen.findByText(/Open the Upstox OAuth page/)).toBeInTheDocument()

    fireEvent.click(screen.getByTestId('broker-action-indmoney'))
    fireEvent.click(screen.getByRole('button', { name: 'Connect with INDmoney MCP' }))
    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/mcp/indmoney/connect', undefined, { params: undefined })
    })
    expect(window.open).toHaveBeenCalledWith(
      'https://mcp.indmoney.com/authorize?client_id=ind-client&state=ind-state', '_blank', 'noopener,noreferrer',
    )
    expect(await screen.findByText(/Open the INDmoney OAuth page/)).toBeInTheDocument()
    expect(screen.getByText(/Read-only by design — no trade, transfer or setting-change capability exists/)).toBeInTheDocument()
  })

  it('starts Kotak Neo login with the 5-character UCC and verifies the QR login', async () => {
    mockApi({ verifyConnected: true })
    vi.clearAllMocks()
    vi.spyOn(window, 'open').mockImplementation(() => null)
    renderSettings()
    fireEvent.click(screen.getByTestId('broker-action-kotak-neo'))

    fireEvent.change(screen.getByTestId('kotak-ucc-input'), { target: { value: 'ab12c' } })
    fireEvent.click(screen.getByRole('button', { name: 'Start Kotak Neo login' }))
    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith(
        '/broker/mcp/kotak-neo/connect', { ucc: 'AB12C' }, { params: undefined },
      )
    })
    expect(window.open).toHaveBeenCalledWith(
      'https://neo.kotaksecurities.com/web/login?token=kotak-token', '_blank', 'noopener,noreferrer',
    )
    const verifyBtn = await screen.findByRole('button', { name: 'Verify login' })
    fireEvent.click(verifyBtn)
    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/mcp/kotak-neo/verify')
    })
    expect(await screen.findByText('Kotak Neo MCP connected · 2 holdings.')).toBeInTheDocument()
  })

  it('rejects Kotak Neo login without a valid UCC before calling the API', async () => {
    renderSettings()
    fireEvent.click(screen.getByTestId('broker-action-kotak-neo'))
    fireEvent.change(screen.getByTestId('kotak-ucc-input'), { target: { value: 'AB' } })
    fireEvent.click(screen.getByRole('button', { name: 'Start Kotak Neo login' }))
    expect(await screen.findByText(/requires your 5-character UCC/)).toBeInTheDocument()
    expect(apiMock.post).not.toHaveBeenCalled()
  })

  it('starts Motilal Oswal login-link flow and verifies login', async () => {
    mockApi({ verifyConnected: true })
    vi.clearAllMocks()
    vi.spyOn(window, 'open').mockImplementation(() => null)
    renderSettings()
    fireEvent.click(screen.getByTestId('broker-action-motilal-oswal'))
    fireEvent.click(screen.getByRole('button', { name: 'Connect with Motilal Oswal MCP' }))

    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/mcp/motilal-oswal/connect', undefined, { params: undefined })
    })
    expect(window.open).toHaveBeenCalledWith(
      'https://invest.motilaloswal.com/openapi/login?session=mo-session', '_blank', 'noopener,noreferrer',
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Verify login' }))
    expect(await screen.findByText('Motilal Oswal MCP connected · 2 holdings.')).toBeInTheDocument()
    expect(screen.getByText(/Strict read-only allowlist/)).toBeInTheDocument()
  })

  it('connects Angel One through the official read-only SmartAPI form', async () => {
    renderSettings()
    fireEvent.click(screen.getByTestId('broker-action-angel-one'))
    expect(screen.getByText(/Angel One has no official MCP server/)).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('API key'), { target: { value: 'akey' } })
    fireEvent.change(screen.getByLabelText('Client code'), { target: { value: 'A123456' } })
    fireEvent.change(screen.getByLabelText('PIN'), { target: { value: '1234' } })
    fireEvent.change(screen.getByLabelText('TOTP code'), { target: { value: '654321' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect Angel One SmartAPI' }))

    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/official-api/angel-one/connect', {
        api_key: 'akey', client_id: 'A123456', pin: '1234', totp: '654321',
      })
    })
    expect(await screen.findByText('Angel One SmartAPI connected · 2 holdings.')).toBeInTheDocument()
    expect(screen.getByText(/PIN and TOTP are used once/)).toBeInTheDocument()
  })

  it('connects ICICI Securities Breeze and Paytm Money Open API forms', async () => {
    renderSettings()
    fireEvent.click(screen.getByTestId('broker-action-icici-securities'))
    fireEvent.change(screen.getByLabelText('AppKey'), { target: { value: 'appkey' } })
    fireEvent.change(screen.getByLabelText('SecretKey'), { target: { value: 'secretkey' } })
    fireEvent.change(screen.getByLabelText('API session token'), { target: { value: 'apisession' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect ICICI Securities Breeze' }))
    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/official-api/icici-securities/connect', {
        app_key: 'appkey', secret_key: 'secretkey', session_token: 'apisession',
      })
    })
    expect(await screen.findByText('ICICI Securities Breeze connected · 2 holdings.')).toBeInTheDocument()

    fireEvent.click(screen.getByTestId('broker-action-paytm-money'))
    fireEvent.change(screen.getByLabelText('API key'), { target: { value: 'pmkey' } })
    fireEvent.change(screen.getByLabelText('API secret'), { target: { value: 'pmsecret' } })
    fireEvent.change(screen.getByLabelText('Request token'), { target: { value: 'pmrequest' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect Paytm Money Open API' }))
    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/official-api/paytm-money/connect', {
        api_key: 'pmkey', api_secret: 'pmsecret', request_token: 'pmrequest',
      })
    })
    expect(await screen.findByText('Paytm Money Open API connected · 2 holdings.')).toBeInTheDocument()
  })

  it('lists Delta Exchange in the separate Global Brokers section and connects via read-only API key', async () => {
    renderSettings()
    expect(await screen.findByTestId('global-brokers-section')).toBeInTheDocument()
    expect(screen.getByText('GLOBAL BROKERS')).toBeInTheDocument()
    const globalRows = await screen.findAllByTestId(/^global-broker-row-/)
    expect(globalRows.map(r => r.getAttribute('data-testid'))).toEqual(['global-broker-row-Delta Exchange'])
    expect(globalRows[0].querySelector('img')?.getAttribute('src')).toBe('/broker-logos/delta-exchange.png')
    expect(screen.getByText('DELTA API · READ-ONLY GET')).toBeInTheDocument()

    fireEvent.click(screen.getByTestId('global-broker-action-delta-exchange'))
    expect(screen.getByText(/Global broker · Delta Exchange India/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('API key'), { target: { value: 'dkey' } })
    fireEvent.change(screen.getByLabelText('API secret'), { target: { value: 'dsecret' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect Delta Exchange API' }))
    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/official-api/delta-exchange/connect', {
        api_key: 'dkey', api_secret: 'dsecret', environment: 'india_prod',
      })
    })
    expect(await screen.findByText('Delta Exchange India API connected · 2 holdings.')).toBeInTheDocument()
  })

  it('shows connected official API state and disconnects it', async () => {
    mockApi({
      brokerStatus: {
        connected: true, broker: 'angel-one', connection_mode: 'official_api', mcp_active_provider: 'angel-one',
        mcp_connections: {
          ...DISCONNECTED_MCP,
          'angel-one': {
            provider: 'angel-one', display_name: 'Angel One SmartAPI', connected: true, requires_reauth: false,
            connected_at: '2026-12-26T10:00:00', validated_at: '2026-12-26T10:00:00',
            mode: 'official_api', active: true, last_error: null,
          },
        },
      },
    })
    vi.clearAllMocks()
    vi.spyOn(window, 'open').mockImplementation(() => null)
    renderSettings()
    fireEvent.click(screen.getByTestId('broker-action-angel-one'))
    expect(await screen.findByText('read-only official API')).toBeInTheDocument()
    expect(screen.getByText('ACTIVE SYNC BROKER')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Disconnect' }))
    await waitFor(() => {
      expect(apiMock.delete).toHaveBeenCalledWith('/broker/official-api/angel-one')
    })
    expect(await screen.findByText('Angel One SmartAPI disconnected.')).toBeInTheDocument()
  })

  it('manages multiple Dhan accounts with initials, rename, incognito link and per-account disconnect', async () => {
    mockApi({
      brokerStatus: {
        connected: true, broker: 'dhan', connection_mode: 'mcp',
        mcp_active_provider: 'dhan', active_account: 'dhan', holdings_count: 420,
        mcp_connections: {
          ...DISCONNECTED_MCP,
          dhan: {
            provider: 'dhan', display_name: 'Dhan MCP', connected: true, requires_reauth: false,
            connected_at: '2026-12-28T10:00:00', validated_at: '2026-12-28T10:00:00',
            mode: 'mcp', active: true, last_error: null, account_count: 2,
          },
        },
        accounts: [
          {
            provider: 'dhan', account_key: 'dhan', short_code: 'SK', label: null,
            connected: true, requires_reauth: false, active: true,
            holdings_count: 184, positions_count: 0, last_error: null,
          },
          {
            provider: 'dhan', account_key: 'dhan-PD', short_code: 'PD', label: null,
            connected: true, requires_reauth: false, active: false,
            holdings_count: 236, positions_count: 0, last_error: null,
          },
        ],
      },
    })
    vi.clearAllMocks()
    renderSettings()
    fireEvent.click(screen.getByTestId('broker-action-dhan'))

    expect(await screen.findByText('CONNECTED DHAN ACCOUNTS (2)')).toBeInTheDocument()
    expect(screen.getAllByText('SK').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('PD').length).toBeGreaterThanOrEqual(1)

    // Rename an account's initials (immutable account key stays dhan-PD/dhan).
    const renameButtons = screen.getAllByRole('button', { name: 'Rename' })
    fireEvent.click(renameButtons[0])
    fireEvent.change(screen.getByLabelText('Account initials for SK'), { target: { value: 'me' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => {
      expect(apiMock.patch).toHaveBeenCalledWith('/broker/accounts/dhan', { short_code: 'ME' })
    })

    // Adding another account requires initials and asks for an Incognito window.
    fireEvent.click(screen.getByRole('button', { name: 'Add another Dhan account' }))
    expect(await screen.findByText(/Enter account initials/)).toBeInTheDocument()
    fireEvent.change(screen.getByTestId('dhan-account-code'), { target: { value: 'PD2' } })
    apiMock.post.mockResolvedValueOnce({
      data: {
        provider: 'dhan', connected: false, mode: 'oauth',
        auth_url: 'https://mcp.dhan.co/authorize?client_id=test&state=pd2',
        account_key: 'dhan-PD2', short_code: 'PD2',
        message: 'Open the Dhan OAuth page, finish login/consent, then return here.',
      },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Add another Dhan account' }))
    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith(
        '/broker/mcp/dhan/connect', { short_code: 'PD2' }, { params: undefined },
      )
    })
    expect(await screen.findByTestId('account-incognito-note')).toBeInTheDocument()
    expect(window.open).not.toHaveBeenCalled()
    expect(screen.getByRole('link', { name: 'Reopen login page' })).toHaveAttribute(
      'href', 'https://mcp.dhan.co/authorize?client_id=test&state=pd2',
    )

    // Per-account disconnect calls the account endpoint, not the whole provider.
    const disconnectButtons = screen.getAllByRole('button', { name: 'Disconnect' })
    fireEvent.click(disconnectButtons[1])
    await waitFor(() => {
      expect(apiMock.delete).toHaveBeenCalledWith('/broker/accounts/dhan-PD')
    })
  })

  it('shows connected MCP broker state and disconnects the active provider', async () => {
    mockApi({
      brokerStatus: {
        connected: true, broker: 'dhan', connection_mode: 'mcp', mcp_active_provider: 'dhan',
        mcp_connections: {
          ...DISCONNECTED_MCP,
          dhan: {
            provider: 'dhan', display_name: 'Dhan MCP', connected: true, requires_reauth: false,
            connected_at: '2026-12-25T10:00:00', validated_at: '2026-12-25T10:00:00',
            mode: 'mcp', active: true, last_error: null,
          },
        },
      },
    })
    vi.clearAllMocks()
    vi.spyOn(window, 'open').mockImplementation(() => null)
    renderSettings()
    fireEvent.click(screen.getByTestId('broker-action-dhan'))

    expect(await screen.findByRole('button', { name: 'Reconnect Dhan MCP' })).toBeInTheDocument()
    expect(screen.getByText('ACTIVE SYNC BROKER')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Disconnect' }))

    await waitFor(() => {
      expect(apiMock.delete).toHaveBeenCalledWith('/broker/mcp/dhan')
    })
    expect(await screen.findByText('Dhan MCP disconnected.')).toBeInTheDocument()
  })
})
