import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SettingsPage } from '../pages/SettingsPage'

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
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
    return Promise.reject(new Error(`unexpected POST ${url}`))
  })
  apiMock.delete.mockImplementation((url: string) => {
    if (startswith(url, '/broker/mcp/')) return Promise.resolve({ data: { status: 'DISCONNECTED' } })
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
  it('renders live platform status, AI provider chain and provider fabric without stale hardcoded config', async () => {
    renderSettings()

    expect((await screen.findAllByText('OpenCodeGo')).length).toBeGreaterThan(0)
    expect(screen.getByText('deepseek-v4.1-flash')).toBeInTheDocument()
    expect(screen.getByText('Nvidia')).toBeInTheDocument()
    expect(screen.getByText('nvidia/nemotron-3.5-lightning-30b-a3b')).toBeInTheDocument()
    expect(screen.getByText(/2 of 3 providers configured/)).toBeInTheDocument()
    expect(screen.getByText('41 / 43')).toBeInTheDocument()
    expect(screen.getByText('DISABLED (local/dev)')).toBeInTheDocument()
    expect(screen.getByText(/DONE · last 2026-12-25 00:33:45 IST · next 2026-12-25 18:00 IST/)).toBeInTheDocument()

    // Broker MCP cards for all three supported brokers (no manifest-only cards left).
    expect(screen.getByRole('button', { name: 'Connect with Dhan MCP' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Connect with Zerodha Kite MCP' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Connect with HDFC Sky MCP' })).toBeInTheDocument()
    expect(screen.getByText('DhanHQ')).toBeInTheDocument()
    expect(screen.getAllByText('HDFC Sky (MCP / Open API)').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Zerodha Kite (Connect / MCP)').length).toBeGreaterThan(0)
    expect(screen.queryByText('MANIFEST ONLY')).not.toBeInTheDocument()
    expect(screen.getAllByText(/ORDER_EXECUTE is prohibited by the current platform scope/).length).toBeGreaterThan(0)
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
  })

  it('resolves a market-data capability through the provider fabric', async () => {
    renderSettings()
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

    expect(await screen.findByRole('button', { name: 'Reconnect Dhan MCP' })).toBeInTheDocument()
    expect(screen.getByText('ACTIVE SYNC BROKER')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Disconnect' }))

    await waitFor(() => {
      expect(apiMock.delete).toHaveBeenCalledWith('/broker/mcp/dhan')
    })
    expect(await screen.findByText('Dhan MCP disconnected.')).toBeInTheDocument()
  })
})
