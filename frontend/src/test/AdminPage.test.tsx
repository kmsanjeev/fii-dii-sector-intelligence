import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AdminPage } from '../pages/AdminPage'

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}))

vi.mock('../api/client', () => ({
  api: apiMock,
  fetchVedaConfiguration: vi.fn(),
  getApiErrorDetail: vi.fn((_err: unknown, fallback: string) => fallback),
  resetVedaConfiguration: vi.fn(),
  updateVedaCapabilityAccess: vi.fn(),
}))

function renderAdmin() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <AdminPage />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.setItem('cfip_user', JSON.stringify({ id: 'u-1', email: 'admin@cfip.io', role: 'admin' }))
  apiMock.get.mockImplementation((url: string) => {
    if (url === '/auth/users') {
      return Promise.resolve({
        data: {
          users: [
            { id: 'u-1', email: 'admin@cfip.io', role: 'admin', active: true, created_at: '2026-12-27T00:00:00' },
            { id: 'u-2', email: 'analyst@cfip.io', role: 'trader', active: true, created_at: '2026-12-27T00:00:00' },
          ],
        },
      })
    }
    if (url === '/auth/api-keys') {
      return Promise.resolve({ data: { keys: [{ id: 'k-1', name: 'research-script', key_prefix: 'cfip_abc', created_at: '2026-12-27T00:00:00', last_used_at: null }] } })
    }
    if (url === '/auth/config') {
      return Promise.resolve({ data: { enabled: false, token_expiry_days: 7 } })
    }
    return Promise.reject(new Error(`unexpected GET ${url}`))
  })
})

describe('AdminPage console', () => {
  it('renders the themed admin hub with sidebar sections and readable user role options', async () => {
    renderAdmin()

    expect(await screen.findByText('admin@cfip.io')).toBeInTheDocument()
    expect(screen.getByText('ADMIN CONSOLE')).toBeInTheDocument()
    expect(screen.getByTestId('admin-tab-users')).toHaveAttribute('aria-current', 'page')
    expect(screen.getByTestId('admin-tab-users').textContent).toContain('Accounts, roles & status')
    expect(screen.getByTestId('admin-tab-apikeys')).toBeInTheDocument()
    expect(screen.getByTestId('admin-tab-config')).toBeInTheDocument()
    expect(screen.getByTestId('admin-tab-veda')).toBeInTheDocument()
    expect(screen.getByText('CREATE USER')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Email')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Password (min 12, upper/lower/digit)')).toBeInTheDocument()

    const roleSelect = await screen.findByLabelText('Role for analyst@cfip.io')
    expect(roleSelect).toHaveValue('trader')
    const options = Array.from(roleSelect.querySelectorAll('option'))
    expect(options.map(o => o.value)).toEqual(['trader', 'admin'])
    expect(options.map(o => o.textContent)).toEqual(['trader', 'admin'])
  })

  it('switches between API keys and Auth Config sections', async () => {
    renderAdmin()
    await screen.findByText('admin@cfip.io')

    fireEvent.click(screen.getByTestId('admin-tab-apikeys'))
    await waitFor(() => expect(screen.getByTestId('admin-tab-apikeys')).toHaveAttribute('aria-current', 'page'))
    expect(await screen.findByText('research-script')).toBeInTheDocument()
    expect(screen.getByText('cfip_abc...')).toBeInTheDocument()

    fireEvent.click(screen.getByTestId('admin-tab-config'))
    expect(await screen.findByText('Authentication DISABLED')).toBeInTheDocument()
    expect(screen.getByLabelText('Session expiry days')).toHaveValue(7)
  })
})
