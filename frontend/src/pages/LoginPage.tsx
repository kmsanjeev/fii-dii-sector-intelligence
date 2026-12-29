import { useEffect, useState, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  fetchAuthMe,
  getApiErrorDetail,
  loginRequest,
  storeAuthSession,
} from '../api/client'
import './LoginPage.css'

type LoginLocationState = { from?: string } | null

export function LoginPage() {
  const [email, setEmail]       = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError]       = useState('')
  const [loading, setLoading]   = useState(false)
  const [authDisabled, setAuthDisabled] = useState(false)
  const navigate = useNavigate()
  const location = useLocation()
  const from = (location.state as LoginLocationState)?.from || '/'

  useEffect(() => {
    let cancelled = false
    fetchAuthMe()
      .then(res => {
        if (cancelled) return
        if (!res.enabled) {
          // Allow signing in with an existing local account even when backend
          // enforcement is disabled, so roles (e.g. admin) can be previewed/switched.
          setAuthDisabled(true)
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
    <div className="auth-page">
      <main className="auth-split">
        {/* Left: dark desk visual */}
        <section className="auth-visual" aria-label="Capital Flow Intelligence Platform">
          <div>
            <div className="auth-brand">
              <span className="auth-brand-mark" aria-hidden="true">
                <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M2.5 13.5l4.7-4.7 3.1 2.6 6.7-6.9" />
                  <path d="M2.5 16.5h15" />
                  <circle cx="10.3" cy="11.4" r="1.5" fill="currentColor" stroke="none" />
                </svg>
              </span>
              <span>
                <span className="auth-brand-name">CAPITAL FLOW</span>
                <span className="auth-brand-sub">Intelligence Platform</span>
              </span>
            </div>
            <div className="auth-dateline">NSE / FII-DII / SECTOR INTELLIGENCE</div>
            <h1 className="auth-headline">Follow the flow before the crowd.</h1>
            <p className="auth-copy">
              Participant flows, sector rotation, stock intelligence and portfolio analytics on one research desk — with broker-synced books and read-only integrations.
            </p>
          </div>

          <div className="auth-graphic" aria-hidden="true">
            <svg viewBox="0 0 480 190" width="480" height="190" fill="none" xmlns="http://www.w3.org/2000/svg">
              <g stroke="#2a2e26" strokeWidth="1">
                <line x1="0" y1="34" x2="480" y2="34" />
                <line x1="0" y1="76" x2="480" y2="76" />
                <line x1="0" y1="118" x2="480" y2="118" />
                <line x1="0" y1="160" x2="480" y2="160" />
                <line x1="60" y1="8" x2="60" y2="170" />
                <line x1="180" y1="8" x2="180" y2="170" />
                <line x1="300" y1="8" x2="300" y2="170" />
                <line x1="420" y1="8" x2="420" y2="170" />
              </g>
              <path
                d="M0 128 C 34 122, 50 112, 70 120 S 106 146, 132 136 S 166 94, 196 108 S 232 138, 258 122 S 292 68, 322 84 S 354 120, 382 100 S 416 46, 444 60 S 466 70, 480 62"
                stroke="#8a85f2"
                strokeWidth="2"
                strokeLinecap="round"
              />
              <path
                d="M0 118 C 44 116, 84 118, 128 116 S 210 112, 252 110 S 330 96, 372 84 S 440 64, 480 58"
                stroke="#d69a30"
                strokeWidth="2"
                strokeLinecap="round"
              />
              <circle cx="132" cy="114" r="4" fill="#131511" stroke="#0e8f62" strokeWidth="2" />
              <circle cx="306" cy="98" r="4" fill="#131511" stroke="#d24a41" strokeWidth="2" />
              <circle cx="382" cy="100" r="4" fill="#131511" stroke="#0e8f62" strokeWidth="2" />
              <g fontFamily="Auth IBM Plex Mono, monospace" fontSize="10" fill="#8f9387">
                <text x="0" y="184">FII / DII FLOW</text>
                <text x="92" y="184">SECTOR MOMENTUM</text>
                <text x="440" y="184" textAnchor="end">INTRADAY / EOD</text>
              </g>
              <line x1="0" y1="174" x2="44" y2="174" stroke="#8a85f2" strokeWidth="2" />
              <line x1="48" y1="174" x2="52" y2="174" stroke="#d69a30" strokeWidth="2" />
            </svg>
          </div>

          <div className="auth-meta">
            <span>Participant flows</span>
            <span>Sector rotation</span>
            <span>Read-only research</span>
          </div>
        </section>

        {/* Right: paper sign-in panel */}
        <section className="auth-form-panel">
          <div className="auth-form-inner">
            <h2 className="auth-title">Sign in</h2>
            <p className="auth-sub">Accounts are created by your workspace administrator.</p>

            {error && (
              <div role="alert" className="auth-alert">
                <span>{error}</span>
              </div>
            )}

            <form className="auth-form" onSubmit={submit}>
              <div className="auth-field">
                <label htmlFor="login-email">Email</label>
                <input
                  id="login-email"
                  className="auth-input"
                  type="email"
                  value={email}
                  onChange={e => setEmail(e.target.value)}
                  required
                  autoFocus
                  placeholder="you@example.com"
                  autoComplete="username"
                />
              </div>

              <div className="auth-field">
                <label htmlFor="login-password">Password</label>
                <div className="auth-password-wrap">
                  <input
                    id="login-password"
                    className="auth-input"
                    type={showPassword ? 'text' : 'password'}
                    value={password}
                    onChange={e => setPassword(e.target.value)}
                    required
                    placeholder="Enter your password"
                    autoComplete="current-password"
                  />
                  <button
                    type="button"
                    className="auth-password-toggle"
                    onClick={() => setShowPassword(v => !v)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                  >
                    {showPassword ? 'Hide' : 'Show'}
                  </button>
                </div>
              </div>

              <button type="submit" className="auth-submit" disabled={loading}>
                {loading ? 'Signing in...' : 'Sign In'}
              </button>
            </form>

            <div className="auth-footer">
              <p>Forgot your password or need an account? Contact your workspace administrator.</p>
              <p data-testid="login-helper-note">
                {authDisabled
                  ? 'Authentication enforcement is disabled in backend config. Sign in with an existing local account to switch roles (e.g. admin), or continue directly to '
                  : 'Auth disabled? Access the platform directly at '}
                <a href="/">the dashboard</a>.
              </p>
              <p>Read-only research terminal. No order placement or broker execution.</p>
            </div>
          </div>
        </section>
      </main>
    </div>
  )
}
