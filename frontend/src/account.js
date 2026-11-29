import { useCallback, useEffect, useState } from 'react'

export const apiBaseUrl = import.meta.env.VITE_API_BASE_URL?.trim().replace(/\/+$/, '')
export const googleLoginUrl = apiBaseUrl ? `${apiBaseUrl}/auth/google/login` : null
export const apiConfigured = Boolean(apiBaseUrl)

export function accountRequest(path, options) {
  return fetch(`${apiBaseUrl}${path}`, {
    ...options,
    credentials: 'include',
    cache: 'no-store',
  })
}

export function useAccount() {
  const [user, setUser] = useState(null)
  const [googleEnabled, setGoogleEnabled] = useState(false)
  const [status, setStatus] = useState(apiBaseUrl ? 'loading' : 'unconfigured')
  const [attempt, setAttempt] = useState(0)
  const [signingOut, setSigningOut] = useState(false)
  const [signOutError, setSignOutError] = useState('')
  const [sessionExpired, setSessionExpired] = useState(false)

  useEffect(() => {
    if (!apiBaseUrl) return
    const controller = new AbortController()

    async function loadAccount() {
      try {
        const response = await accountRequest('/auth/me', { signal: controller.signal })
        if (!response.ok) throw new Error('Account request failed')
        const account = await response.json()
        if (controller.signal.aborted) return
        setUser(account.user ?? null)
        setGoogleEnabled(account.google_enabled === true)
        setStatus('ready')
      } catch {
        if (!controller.signal.aborted) setStatus('error')
      }
    }

    loadAccount()
    return () => controller.abort()
  }, [attempt])

  function retry() {
    setStatus('loading')
    setAttempt((previous) => previous + 1)
  }

  const expireSession = useCallback(() => {
    setUser(null)
    setSessionExpired(true)
  }, [])

  async function signOut() {
    setSigningOut(true)
    setSignOutError('')
    try {
      const response = await accountRequest('/auth/logout', { method: 'POST' })
      if (!response.ok) throw new Error('Sign-out request failed')
      setUser(null)
      setSessionExpired(false)
    } catch {
      setSignOutError('Could not sign out. Please try again.')
    } finally {
      setSigningOut(false)
    }
  }

  return { user, googleEnabled, status, retry, expireSession, sessionExpired, signingOut, signOut, signOutError }
}
