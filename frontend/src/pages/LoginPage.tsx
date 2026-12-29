import { useEffect, useState, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  fetchAuthMe,
  getApiErrorDetail,
  loginRequest,
  storeAuthSession,
} from '../api/client'

type LoginLocationState = { from?: string } | null

export function LoginPage() {
  const [email, setEmail]       = useState('')
  const [password, setPassword] = useState('')
  const [error, setError]       = useState('')
  const [loading, setLoading]   = useState(false)
  const navigate = useNavigate()
  const location = useLocation()
  const from = (location.state as LoginLocationState)?.from || '/'

  useEffect(() => {
    let cancelled = false
    fetchAuthMe()
      .then(res => {
        if (cancelled) return
        if (!res.enabled) {
          navigate('/', { replace: true })
          return
        }
        if (res.user) navigate(from, { replace: true })
      })
      .catch(() => { /* stay on login if backend is unreachable */ })
    return () => { cancelled = true }
  }, [navigate, from])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError(''); setLoading(true)
    try {
      const data = await loginRequest(email, password)
      storeAuthSession(data.token, data.user)
      navigate(from, { replace: true })
    } catch (err) {
      setError(getApiErrorDetail(err, 'Login failed'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={{
      minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center',
      backgroundColor: '#0A0D14', color: '#E2E8F0',
    }}>
      <div style={{
        width: 380, padding: 40, borderRadius: 12,
        border: '1px solid #1E2332', backgroundColor: '#141720',
      }}>
        <div style={{ textAlign: 'center', marginBottom: 32 }}>
          <div style={{ fontSize: 13, fontWeight: 700, letterSpacing: 4, color: '#22C55E', marginBottom: 8 }}>
            CAPITAL FLOW
          </div>
          <div style={{ fontSize: 20, fontWeight: 700 }}>Intelligence Platform</div>
          <div style={{ fontSize: 13, color: '#64748B', marginTop: 6 }}>Sign in to continue</div>
        </div>

        <form onSubmit={submit}>
          <div style={{ marginBottom: 16 }}>
            <label htmlFor="login-email" style={{ fontSize: 12, color: '#64748B', display: 'block', marginBottom: 6 }}>Email</label>
            <input
              id="login-email"
              type="email" value={email} onChange={e => setEmail(e.target.value)}
              required autoFocus placeholder="admin@localhost" autoComplete="username"
              style={{
                width: '100%', boxSizing: 'border-box',
                background: '#1E2332', border: '1px solid #2D3348',
                color: '#E2E8F0', padding: '10px 12px', borderRadius: 8, fontSize: 14,
              }}
            />
          </div>

          <div style={{ marginBottom: 24 }}>
            <label htmlFor="login-password" style={{ fontSize: 12, color: '#64748B', display: 'block', marginBottom: 6 }}>Password</label>
            <input
              id="login-password"
              type="password" value={password} onChange={e => setPassword(e.target.value)}
              required placeholder="Password" autoComplete="current-password"
              style={{
                width: '100%', boxSizing: 'border-box',
                background: '#1E2332', border: '1px solid #2D3348',
                color: '#E2E8F0', padding: '10px 12px', borderRadius: 8, fontSize: 14,
              }}
            />
          </div>

          {error && (
            <div role="alert" style={{ padding: '10px 12px', borderRadius: 6, background: '#3B1F1F', color: '#FCA5A5', fontSize: 13, marginBottom: 16 }}>
              {error}
            </div>
          )}

          <button
            type="submit" disabled={loading}
            style={{
              width: '100%', padding: '11px 0', borderRadius: 8, border: 'none',
              background: loading ? '#1E2332' : '#22C55E',
              color: loading ? '#64748B' : '#000',
              fontWeight: 700, fontSize: 14, cursor: loading ? 'default' : 'pointer',
            }}
          >
            {loading ? 'Signing in...' : 'Sign In'}
          </button>
        </form>

        <div style={{ marginTop: 24, padding: 12, borderRadius: 6, background: '#1A1D2E', fontSize: 12, color: '#64748B' }}>
          Auth disabled? Access the platform directly at{' '}
          <a href="/" style={{ color: '#22C55E' }}>the dashboard</a>.
        </div>
      </div>
    </div>
  )
}
