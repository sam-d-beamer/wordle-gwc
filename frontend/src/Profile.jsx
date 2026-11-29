import { useEffect, useState } from 'react'
import { accountRequest } from './account.js'
import { formatDuration, formatPoints } from './play.js'
import { Loading, SignInLink } from './Waking.jsx'

const dateFormat = new Intl.DateTimeFormat('en-AU', { dateStyle: 'long', timeZone: 'Australia/Sydney' })
const shortDateFormat = new Intl.DateTimeFormat('en-AU', { day: 'numeric', month: 'short', timeZone: 'Australia/Sydney' })

const modeLabels = { daily: 'Daily', solo: 'Solo', practice: 'Practice', league: 'League' }

function Accolades({ items }) {
  if (!items?.length) return null
  return (
    <>
      <h3>Accolades</h3>
      <ul className="accolades">
        {items.map((item) => (
          <li key={item.key}>
            <span className="accolade-label">{item.label}{item.record && <span className="badge">★ Record</span>}</span>
            <strong>{formatDuration(item.duration_ms)}</strong>
            <span className="accolade-detail">{item.answer.toUpperCase()} · {modeLabels[item.mode] ?? item.mode}</span>
          </li>
        ))}
      </ul>
    </>
  )
}

function Summary({ label, stats }) {
  if (!stats || stats.holes_played === 0) return null
  return (
    <>
      <h3>{label}</h3>
      <dl className="results-summary">
        <div><dt>Holes played</dt><dd>{stats.holes_played}</dd></div>
        <div><dt>Solved</dt><dd>{stats.holes_solved}</dd></div>
        <div><dt>Total</dt><dd>{formatPoints(stats.total_points)}</dd></div>
        <div><dt>Best hole</dt><dd>{formatPoints(stats.best_points)}</dd></div>
      </dl>
    </>
  )
}

function Results({ soloStats, dailyStats, practiceStats, accolades, holes }) {
  if (holes.length === 0) {
    return <p>No saved holes yet. <a href="#play/daily">Play today’s word</a> to start your scorecard.</p>
  }

  return (
    <>
      <Accolades items={accolades} />
      <Summary label="Daily" stats={dailyStats} />
      <Summary label="Solo (earlier holes)" stats={soloStats} />
      <Summary label="Practice" stats={practiceStats} />
      <h3>Recent holes</h3>
      <div className="table-scroll">
      <table className="results-table">
        <thead>
          <tr>
            <th scope="col">Date</th><th scope="col">Mode</th><th scope="col">Word</th>
            <th scope="col">Guesses</th><th scope="col">Time</th><th scope="col">Points</th>
          </tr>
        </thead>
        <tbody>
          {holes.map((hole) => (
            <tr key={hole.id}>
              <td>{hole.completed_at ? shortDateFormat.format(new Date(hole.completed_at)) : ''}</td>
              <td>{modeLabels[hole.mode] ?? hole.mode}</td>
              <td>{hole.answer.toUpperCase()}</td>
              <td>{hole.status === 'solved' ? hole.attempts : 'X'}</td>
              <td>{formatDuration(hole.duration_ms)}</td>
              <td>{formatPoints(hole.points)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
    </>
  )
}

function PlayerDetails({ user, onSessionExpired }) {
  const [joinedAt, setJoinedAt] = useState(null)
  const [results, setResults] = useState(null)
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
        setResults({ soloStats: profile.solo_stats, dailyStats: profile.daily_stats, practiceStats: profile.practice_stats, accolades: profile.accolades ?? [], holes: profile.recent_holes ?? [] })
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
      {status === 'loading' && <Loading>Loading profile details…</Loading>}
      {status === 'ready' && results && <Results {...results} />}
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
        {account.status === 'loading' && <Loading>Checking your sign-in status…</Loading>}
        {account.status === 'error' && (
          <>
            <p role="alert">Could not check your sign-in status.</p>
            <button className="account-button" type="button" onClick={account.retry}>Retry</button>
          </>
        )}
        {account.user && (
          <>
            <PlayerDetails key={account.user.id} user={account.user} onSessionExpired={account.expireSession} />
            <div className="profile-footer">
              <button className="sign-out-button" type="button" onClick={account.signOut} disabled={account.signingOut}>
                {account.signingOut ? 'Signing out…' : 'Sign out'}
              </button>
              {account.signOutError && <p role="alert">{account.signOutError}</p>}
            </div>
          </>
        )}
        {!account.user && (account.status === 'ready' || account.status === 'unconfigured') && (
          <>
            <h2>Sign in to Wordle Golf</h2>
            {loginFailed && <p role="alert">Google sign-in didn’t complete. You can try again.</p>}
            {account.sessionExpired && <p role="status">Your session expired. Sign in again to view your profile.</p>}
            {account.googleEnabled ? (
              <SignInLink className="account-button">Continue with Google</SignInLink>
            ) : (
              <>
                <p>Google sign-in is currently unavailable. You can <a href="#play/practice">play Practice as a guest</a>.</p>
                <button className="account-button" type="button" disabled>Continue with Google</button>
              </>
            )}
          </>
        )}
      </section>
    </main>
  )
}
