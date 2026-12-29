import { useEffect, useState, type ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import {
  AUTH_CHANGED_EVENT,
  AUTH_EXPIRED_EVENT,
  clearAuthSession,
  fetchAuthMe,
  getApiErrorDetail,
  getStoredAuthUser,
  syncStoredAuthUser,
  type AuthUser,
} from '../../api/client'

type Phase = 'checking' | 'ready' | 'error'

export function AuthGate({ children }: { children: ReactNode }) {
  const location = useLocation()
  const [phase, setPhase] = useState<Phase>('checking')
  const [enabled, setEnabled] = useState(false)
  const [user, setUser] = useState<AuthUser | null>(() => getStoredAuthUser())
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let cancelled = false
    setPhase('checking')
    setError('')
    fetchAuthMe()
      .then(res => {
        if (cancelled) return
        if (!res.enabled) {
          // Backend auth is disabled (local/dev). Do not clear a locally stored
          // login session so the header Login / role switcher still works.
          setEnabled(false)
          setUser(getStoredAuthUser())
          setPhase('ready')
          return
        }
        setEnabled(true)
        if (res.user) {
          syncStoredAuthUser(res.user)
          setUser(res.user)
        } else {
          clearAuthSession('silent')
          setUser(null)
        }
        setPhase('ready')
      })
      .catch(err => {
        if (cancelled) return
        const status = (err as { response?: { status?: number } } | null)?.response?.status
        if (status === 401) {
          clearAuthSession('silent')
          setEnabled(true)
          setUser(null)
          setPhase('ready')
          return
        }
        setError(getApiErrorDetail(err, 'Could not verify your session'))
        setPhase('error')
      })
    return () => { cancelled = true }
  }, [attempt])

  useEffect(() => {
    const syncFromStorage = () => setUser(getStoredAuthUser())
    const onExpired = () => setUser(null)
    const onStorage = (event: StorageEvent) => {
      if (event.key === null || event.key === 'cfip_token' || event.key === 'cfip_user') {
        syncFromStorage()
      }
    }
    window.addEventListener(AUTH_CHANGED_EVENT, syncFromStorage)
    window.addEventListener(AUTH_EXPIRED_EVENT, onExpired)
    window.addEventListener('storage', onStorage)
    return () => {
      window.removeEventListener(AUTH_CHANGED_EVENT, syncFromStorage)
      window.removeEventListener(AUTH_EXPIRED_EVENT, onExpired)
      window.removeEventListener('storage', onStorage)
    }
  }, [])

  if (phase === 'checking') {
    return (
      <div
        role="status"
        style={{
          minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center',
          backgroundColor: '#0A0D14', color: '#94A3B8', fontSize: 13,
        }}
      >
        Checking session...
      </div>
    )
  }

  if (phase === 'error') {
    return (
      <div
        role="alert"
        style={{
          minHeight: '100vh', display: 'flex', flexDirection: 'column',
          alignItems: 'center', justifyContent: 'center', gap: 12,
          backgroundColor: '#0A0D14', color: '#E2E8F0', padding: 24,
        }}
      >
        <div style={{ fontSize: 14, fontWeight: 700 }}>Authentication check failed</div>
        <div style={{ fontSize: 12, color: '#94A3B8', maxWidth: 420, textAlign: 'center' }}>{error}</div>
        <button
          type="button"
          onClick={() => setAttempt(n => n + 1)}
          style={{
            padding: '6px 16px', borderRadius: 6, border: '1px solid #22C55E',
            background: 'transparent', color: '#22C55E', cursor: 'pointer', fontSize: 12,
          }}
        >
          Retry
        </button>
      </div>
    )
  }

  if (!enabled) return <>{children}</>

  if (!user) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    )
  }

  return <>{children}</>
}
