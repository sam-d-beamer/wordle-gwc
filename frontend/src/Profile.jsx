import { useEffect, useState } from 'react'
import { accountRequest, googleLoginUrl } from './account.js'

const dateFormat = new Intl.DateTimeFormat('en-AU', { dateStyle: 'long', timeZone: 'Australia/Sydney' })

function PlayerDetails({ user, onSessionExpired }) {
  const [joinedAt, setJoinedAt] = useState(null)
  const [status, setStatus] = useState('loading')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    async function loadProfile() {
      try {
        const response = await accountRequest('/profile', { signal: controller.signal })
        if (controller.signal.aborted) return
        if (response.status === 401) {
          onSessionExpired()
          return
        }
        if (!response.ok) throw new Error('Profile request failed')
        const profile = await response.json()
        if (controller.signal.aborted) return
        if (profile.user?.id !== user.id) {
          onSessionExpired()
          return
        }
        const date = profile.user.joined_at && new Date(profile.user.joined_at)
        setJoinedAt(date && !Number.isNaN(date.getTime()) ? date : null)
        setStatus('ready')
      } catch {
        if (!controller.signal.aborted) setStatus('error')
      }
    }

    loadProfile()
    return () => controller.abort()
  }, [attempt, onSessionExpired, user.id])

  return (
    <>
      <h2>{user.display_name}</h2>
      {joinedAt && <p>Member since <time dateTime={joinedAt.toISOString()}>{dateFormat.format(joinedAt)}</time></p>}
      {status === 'loading' && <p role="status">Loading profile details…</p>}
      {status === 'error' && (
        <>
          <p role="alert">Could not load your profile details.</p>
          <button className="account-button" type="button" onClick={() => {
            setStatus('loading')
            setAttempt((previous) => previous + 1)
          }}>Retry</button>
        </>
      )}
    </>
  )
}

export default function Profile({ account, loginFailed }) {
  return (
    <main className="profile-page">
      <h1 tabIndex={-1}>Profile</h1>
      <section className="profile-card" aria-label="Account">
        {account.status === 'loading' && <p role="status">Checking your sign-in status…</p>}
        {account.status === 'error' && (
          <>
            <p role="alert">Could not check your sign-in status.</p>
            <button className="account-button" type="button" onClick={account.retry}>Retry</button>
          </>
        )}
        {account.user && (
          <PlayerDetails key={account.user.id} user={account.user} onSessionExpired={account.expireSession} />
        )}
        {!account.user && (account.status === 'ready' || account.status === 'unconfigured') && (
          <>
            <h2>Sign in to Wordle Golf</h2>
            {loginFailed && <p role="alert">Google sign-in didn’t complete. You can try again.</p>}
            {account.sessionExpired && <p role="status">Your session expired. Sign in again to view your profile.</p>}
            {account.googleEnabled ? (
              <a className="account-button" href={googleLoginUrl}>Continue with Google</a>
            ) : (
              <>
                <p>Google sign-in is currently unavailable. You can <a href="#practice">play Practice as a guest</a>.</p>
                <button className="account-button" type="button" disabled>Continue with Google</button>
              </>
            )}
          </>
        )}
      </section>
    </main>
  )
}
