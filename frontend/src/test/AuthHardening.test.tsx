import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it } from 'vitest'
import type { AxiosAdapter } from 'axios'
import {
  api,
  getApiErrorDetail,
  storeAuthSession,
  streamSse,
  type AuthUser,
} from '../api/client'
import { AuthGate } from '../components/auth/AuthGate'
import { LoginPage } from '../pages/LoginPage'

const originalAdapter = api.defaults.adapter
const USER: AuthUser = { id: 'u-1', email: 'admin@example.com', role: 'admin', active: true }

type MockResult = { status: number; data: unknown }

type AdapterConfig = {
  url?: string
  method?: string
  data?: unknown
  headers?: unknown
  onDownloadProgress?: (event: unknown) => void
}

function setAdapter(handler: (config: AdapterConfig) => MockResult) {
  api.defaults.adapter = (async (config: AdapterConfig) => {
    const result = handler(config)
    const response = {
      data: result.data,
      status: result.status,
      statusText: result.status >= 200 && result.status < 300 ? 'OK' : 'Error',
      headers: {},
      config,
      request: null,
    }
    if (result.status >= 200 && result.status < 300) return response
    return Promise.reject({
      isAxiosError: true,
      response,
      config,
      message: `Request failed with status code ${result.status}`,
      toJSON: () => ({}),
      name: 'AxiosError',
    })
  }) as unknown as AxiosAdapter
}

function renderGated(initialPath = '/secret') {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <Routes>
        <Route path="/login" element={<div>Login Screen</div>} />
        <Route path="*" element={<AuthGate><div>Protected Content</div></AuthGate>} />
      </Routes>
    </MemoryRouter>,
  )
}

afterEach(() => {
  api.defaults.adapter = originalAdapter
  localStorage.clear()
})

describe('AuthGate and auth interceptor', () => {
  it('allows protected content when backend auth is disabled', async () => {
    setAdapter(() => ({ status: 200, data: { enabled: false, user: null } }))
    renderGated('/secret')
    expect(await screen.findByText('Protected Content')).toBeInTheDocument()
  })

  it('redirects unauthenticated users to login when auth is enabled', async () => {
    setAdapter(() => ({ status: 200, data: { enabled: true, user: null } }))
    renderGated('/rsi-cross/screener?signal=cross_up')
    expect(await screen.findByText('Login Screen')).toBeInTheDocument()
    expect(screen.queryByText('Protected Content')).not.toBeInTheDocument()
  })

  it('renders protected content and syncs user when auth is enabled and valid', async () => {
    localStorage.setItem('cfip_token', 'token-1')
    setAdapter(() => ({ status: 200, data: { enabled: true, user: USER } }))
    renderGated('/secret')
    expect(await screen.findByText('Protected Content')).toBeInTheDocument()
    expect(JSON.parse(localStorage.getItem('cfip_user') || 'null')).toMatchObject({ email: USER.email, role: 'admin' })
  })

  it('clears the session and redirects to login on a protected 401', async () => {
    localStorage.setItem('cfip_token', 'expired-token')
    localStorage.setItem('cfip_user', JSON.stringify(USER))
    setAdapter(config => {
      if (config.url === '/auth/me') return { status: 200, data: { enabled: true, user: USER } }
      return { status: 401, data: { detail: 'Authentication required' } }
    })
    renderGated('/portfolio')
    expect(await screen.findByText('Protected Content')).toBeInTheDocument()

    await act(async () => {
      await api.get('/protected').catch(() => undefined)
    })

    expect(await screen.findByText('Login Screen')).toBeInTheDocument()
    expect(localStorage.getItem('cfip_token')).toBeNull()
    expect(localStorage.getItem('cfip_user')).toBeNull()
  })

  it('does not clear the session on a failed login attempt', async () => {
    storeAuthSession('existing-token', USER)
    setAdapter(() => ({ status: 401, data: { detail: 'Invalid email or password' } }))
    await expect(api.post('/auth/login', { email: 'x@y.z', password: 'bad' })).rejects.toBeTruthy()
    expect(localStorage.getItem('cfip_token')).toBe('existing-token')
  })

  it('extracts backend error detail from failed responses', () => {
    const detail = getApiErrorDetail(
      { response: { status: 401, data: { detail: 'Invalid email or password' } } },
      'Login failed',
    )
    expect(detail).toBe('Invalid email or password')
  })

  it('streams SSE frames through the authenticated axios client', async () => {
    const chunk1 = 'data: {"line":"one"}\n\n'
    const chunk2 = 'data: {"line":"two","all_done":true}\n\n'
    setAdapter(config => {
      config.onDownloadProgress?.({ event: { target: { responseText: chunk1 } } })
      config.onDownloadProgress?.({ event: { target: { responseText: chunk1 + chunk2 } } })
      return { status: 200, data: chunk1 + chunk2 }
    })
    const messages: Record<string, unknown>[] = []
    await streamSse('/data/run/test', message => messages.push(message))
    expect(messages).toEqual([
      { line: 'one' },
      { line: 'two', all_done: true },
    ])
  })

  it('attaches the stored bearer token to axios requests including logout', async () => {
    localStorage.setItem('cfip_token', 'logout-token')
    let authHeader: unknown
    let seenUrl: string | undefined
    setAdapter(config => {
      seenUrl = config.url
      const headers = config.headers as { get?: (name: string) => unknown }
      authHeader = headers.get?.('Authorization')
      return { status: 200, data: { message: 'Logged out' } }
    })

    await api.post('/auth/logout')
    expect(seenUrl).toBe('/auth/logout')
    expect(authHeader).toBe('Bearer logout-token')
  })
})

describe('LoginPage', () => {
  it('logs in through axios, stores the session, and returns to the intended page', async () => {
    setAdapter(config => {
      if (config.url === '/auth/me') return { status: 200, data: { enabled: true, user: null } }
      if (config.url === '/auth/login') {
        const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data
        if (body?.email === 'admin@example.com' && body?.password === 'StrongAdmin123') {
          return { status: 200, data: { token: 'new-token', user: USER } }
        }
        return { status: 401, data: { detail: 'Invalid email or password' } }
      }
      return { status: 404, data: { detail: 'not found' } }
    })

    render(
      <MemoryRouter initialEntries={[{ pathname: '/login', state: { from: '/rsi-cross/screener' } }]}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/rsi-cross/screener" element={<div>RSI Screener Target</div>} />
          <Route path="*" element={<div>Home Target</div>} />
        </Routes>
      </MemoryRouter>,
    )

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'admin@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'StrongAdmin123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign In' }))

    expect(await screen.findByText('RSI Screener Target')).toBeInTheDocument()
    expect(localStorage.getItem('cfip_token')).toBe('new-token')
    expect(JSON.parse(localStorage.getItem('cfip_user') || 'null')).toMatchObject({ email: USER.email })
  })

  it('shows the server error on invalid credentials', async () => {
    setAdapter(config => {
      if (config.url === '/auth/me') return { status: 200, data: { enabled: true, user: null } }
      return { status: 401, data: { detail: 'Invalid email or password' } }
    })

    render(
      <MemoryRouter initialEntries={['/login']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="*" element={<div>Home Target</div>} />
        </Routes>
      </MemoryRouter>,
    )

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'admin@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'wrong-password' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign In' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid email or password')
    await waitFor(() => expect(screen.queryByText('Home Target')).not.toBeInTheDocument())
    expect(localStorage.getItem('cfip_token')).toBeNull()
  })
})
