import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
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
    source_authority: 'DhanHQ API',
    licensing_state: 'PROVIDER_REVIEWED',
    capabilities: ['HOLDINGS', 'LIVE_LTP', 'LIVE_QUOTE'],
    limitations: ['Data API plan entitlement must be active for live calls.'],
    auth_modes: ['ACCESS_TOKEN', 'API_KEY_OAUTH'],
    documentation_url: 'https://dhanhq.co/docs/v2/',
  },
  {
    provider_id: 'zerodha-kite',
    display_name: 'Zerodha Kite Connect',
    provider_type: 'BROKER',
    source_authority: 'Kite Connect API',
    licensing_state: 'PROVIDER_REVIEWED',
    capabilities: [],
    limitations: ['Manifest only -- adapter not implemented.'],
    auth_modes: ['REDIRECT_REQUEST_TOKEN'],
    documentation_url: 'https://kite.trade/docs/connect/v3/',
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

function mockApi() {
  fetchHealthMock.mockResolvedValue({ status: 'ok', datasets_loaded: 41, datasets_total: 43 })
  apiMock.get.mockImplementation((url: string) => {
    switch (url) {
      case '/broker/status':
        return Promise.resolve({
          data: {
            connected: false, broker: null, client_id: null, credentials_set_at: null,
            holdings_count: 0, last_synced: null,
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
    if (url === '/broker/auth') return Promise.resolve({ data: { valid: true, status: 'SAVED' } })
    return Promise.reject(new Error(`unexpected POST ${url}`))
  })
  apiMock.delete.mockResolvedValue({ data: { status: 'CLEARED' } })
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
  mockApi()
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

    // Provider fabric manifests + states
    expect(await screen.findByText('DhanHQ')).toBeInTheDocument()
    expect(screen.getAllByText('Zerodha Kite Connect').length).toBeGreaterThan(0)
    expect(screen.getByText(/MANIFEST ONLY/)).toBeInTheDocument()
    expect(screen.getByText(/ORDER_EXECUTE is prohibited by the current platform scope/)).toBeInTheDocument()
    expect(screen.getByText('RESEARCH READY')).toBeInTheDocument()
    expect(screen.getByText('MCP DISABLED')).toBeInTheDocument()

    // Old hardcoded/stale settings content must be gone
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

  it('connects Dhan through the existing encrypted broker auth flow', async () => {
    renderSettings()

    fireEvent.change(await screen.findByLabelText('Dhan client ID'), { target: { value: '1100123456' } })
    fireEvent.change(screen.getByLabelText('Dhan access token'), { target: { value: 'token-123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect Dhan' }))

    await waitFor(() => {
      expect(apiMock.post).toHaveBeenCalledWith('/broker/auth', {
        broker: 'dhan', client_id: '1100123456', access_token: 'token-123',
      })
    })
    expect(await screen.findByText('Connected successfully.')).toBeInTheDocument()
  })
})
