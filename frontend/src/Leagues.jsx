import { useCallback, useEffect, useState } from 'react'
import { accountRequest } from './account.js'
import { DEFAULT_CALENDAR, DEFAULT_TIMEZONE, errorMessage, formatJoinCode, isJoinCode, normalizeJoinCode, timezoneOptions } from './leagues.js'
import LeagueHoles from './LeagueHoles.jsx'
import { Loading, SignInLink } from './Waking.jsx'

const jsonHeaders = { 'Content-Type': 'application/json' }
const zones = timezoneOptions()

function useLeagueApi(expireSession) {
  return useCallback(async (path, options) => {
    const response = await accountRequest(path, options)
    if (response.status === 401) {
      expireSession()
      return { ok: false, status: 401, data: null }
    }
    const data = response.status === 204 ? null : await response.json().catch(() => null)
    return { ok: response.ok, status: response.status, data }
  }, [expireSession])
}

function LeagueDetail({ id, onBack, onLeft, api, userId }) {
  const [league, setLeague] = useState(null)
  const [status, setStatus] = useState('loading')
  const [message, setMessage] = useState('')
  const [copied, setCopied] = useState(false)
  const [busy, setBusy] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let current = true
    api(`/leagues/${id}`)
      .then(({ ok, status: code, data }) => {
        if (!current || code === 401) return
        if (ok) {
          setLeague(data.league)
          setStatus('ready')
        } else {
          setStatus(code === 404 ? 'missing' : 'error')
        }
      })
      .catch(() => current && setStatus('error'))
    return () => { current = false }
  }, [api, attempt, id])

  async function copyCode() {
    try {
      await navigator.clipboard.writeText(league.join_code)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      setMessage('Copy failed. Select the code and copy it instead.')
    }
  }

  async function leave() {
    setBusy(true)
    setMessage('')
    try {
      const { ok, data, status: code } = await api(`/leagues/${id}/leave`, { method: 'POST' })
      if (ok) onLeft()
      else if (code !== 401) setMessage(errorMessage(data, 'Could not leave the league.'))
    } catch {
      setMessage('Could not reach the server. Try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="profile-card" aria-label="League">
      <button className="link-button" type="button" onClick={onBack}>← All leagues</button>
      {status === 'loading' && <Loading>Loading league…</Loading>}
      {status === 'missing' && <p role="alert">That league couldn’t be found. You may have left it.</p>}
      {status === 'error' && (
        <>
          <p role="alert">Could not load this league.</p>
          <button className="account-button" type="button" onClick={() => { setStatus('loading'); setAttempt((n) => n + 1) }}>Retry</button>
        </>
      )}
      {status === 'ready' && league && (
        <>
          <h2>{league.name}</h2>
          <p>{league.member_count} {league.member_count === 1 ? 'player' : 'players'} · {league.word_source === 'daily' ? 'NYT word of the day' : 'Random words'} · {league.timezone} · {league.holiday_calendar_name} public holidays</p>
          <div className="join-code">
            <span>Invite code</span>
            <strong aria-label={`Invite code ${league.join_code.split('').join(' ')}`}>{formatJoinCode(league.join_code)}</strong>
            <button className="account-button" type="button" onClick={copyCode}>{copied ? 'Copied' : 'Copy'}</button>
          </div>
          <h3>Players</h3>
          <ol className="member-list">
            {league.members.map((member) => (
              <li key={member.id}>
                {member.display_name}
                {member.is_you && <span className="member-tag"> (you)</span>}
                {member.role === 'owner' && <span className="member-tag"> · owner</span>}
              </li>
            ))}
          </ol>
          <LeagueHoles leagueId={league.id} isOwner={league.role === 'owner'} api={api} userId={userId} />
          {league.role !== 'owner' && (
            <button className="sign-out-button" type="button" onClick={leave} disabled={busy}>Leave league</button>
          )}
          {message && <p role="alert">{message}</p>}
        </>
      )}
    </section>
  )
}

export default function Leagues({ account, initialLeague = null }) {
  const { user, expireSession } = account
  const userId = user?.id
  const api = useLeagueApi(expireSession)
  const [leagues, setLeagues] = useState([])
  const [status, setStatus] = useState('loading')
  const [selected, setSelected] = useState(initialLeague)
  const [attempt, setAttempt] = useState(0)
  const [name, setName] = useState('')
  const [timezone, setTimezone] = useState(DEFAULT_TIMEZONE)
  const [wordSource, setWordSource] = useState('')
  const [calendars, setCalendars] = useState([DEFAULT_CALENDAR])
  const [calendar, setCalendar] = useState(DEFAULT_CALENDAR.code)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  useEffect(() => {
    if (!userId) return undefined
    let current = true
    api('/leagues')
      .then(({ ok, status: code, data }) => {
        if (!current || code === 401) return
        if (ok) {
          setLeagues(data.leagues)
          setStatus('ready')
        } else {
          setStatus('error')
        }
      })
      .catch(() => current && setStatus('error'))
    return () => { current = false }
  }, [api, attempt, userId])

  useEffect(() => {
    if (!userId) return undefined
    let current = true
    // If this fails the form still offers the default calendar.
    api('/leagues/options')
      .then(({ ok, data }) => current && ok && setCalendars(data.holiday_calendars))
      .catch(() => {})
    return () => { current = false }
  }, [api, userId])

  async function submit(path, body, onSuccess, failure) {
    setBusy(true)
    setMessage('')
    try {
      const { ok, status: code, data } = await api(path, { method: 'POST', headers: jsonHeaders, body: JSON.stringify(body) })
      if (ok) {
        onSuccess(data.league)
      } else if (code !== 401) {
        setMessage(errorMessage(data, failure))
      }
    } catch {
      setMessage('Could not reach the server. Try again.')
    } finally {
      setBusy(false)
    }
  }

  function showLeague(league) {
    setLeagues((current) => (current.some(({ id }) => id === league.id) ? current : [...current, league]))
    setSelected(league.id)
    setAttempt((n) => n + 1)
    setName('')
    setCode('')
  }

  function createLeague(event) {
    event.preventDefault()
    if (!name.trim()) {
      setMessage('Give the league a name.')
      return
    }
    if (!wordSource) {
      setMessage('Choose which words the league plays.')
      return
    }
    submit('/leagues', { name, timezone, word_source: wordSource, holiday_calendar: calendar }, showLeague, 'Could not create the league.')
  }

  function joinLeague(event) {
    event.preventDefault()
    if (!isJoinCode(code)) {
      setMessage('Invite codes have 8 letters and numbers, like ABCD-2345.')
      return
    }
    submit('/leagues/join', { code: normalizeJoinCode(code) }, showLeague, 'Could not join that league.')
  }

  let body
  if (account.status === 'loading') {
    body = <Loading>Checking your sign-in status…</Loading>
  } else if (account.status === 'error') {
    body = (
      <section className="profile-card">
        <p role="alert">Could not check your sign-in status.</p>
        <button className="account-button" type="button" onClick={account.retry}>Retry</button>
      </section>
    )
  } else if (!user) {
    body = (
      <section className="profile-card" aria-label="Sign in required">
        <h2>Sign in to join a league</h2>
        {account.sessionExpired && <p role="status">Your session expired. Sign in again to see your leagues.</p>}
        <p>Leagues are for signed-in players so everyone’s results stay with them. You can still <a href="#play/practice">play Practice as a guest</a>.</p>
        {account.googleEnabled ? (
          <SignInLink className="account-button">Continue with Google</SignInLink>
        ) : (
          <button className="account-button" type="button" disabled>Continue with Google</button>
        )}
      </section>
    )
  } else if (selected) {
    body = (
      <LeagueDetail
        key={selected}
        id={selected}
        api={api}
        userId={userId}
        onBack={() => { setSelected(null); setMessage('') }}
        onLeft={() => { setSelected(null); setAttempt((n) => n + 1) }}
      />
    )
  } else {
    body = (
      <>
        <section className="profile-card" aria-label="Your leagues">
          <h2>Your leagues</h2>
          {status === 'loading' && <Loading>Loading your leagues…</Loading>}
          {status === 'error' && (
            <>
              <p role="alert">Could not load your leagues.</p>
              <button className="account-button" type="button" onClick={() => { setStatus('loading'); setAttempt((n) => n + 1) }}>Retry</button>
            </>
          )}
          {status === 'ready' && leagues.length === 0 && <p>You’re not in a league yet. Create one or join with an invite code.</p>}
          {status === 'ready' && leagues.length > 0 && (
            <ul className="league-list">
              {leagues.map((league) => (
                <li key={league.id}>
                  <button type="button" onClick={() => setSelected(league.id)}>
                    <span>{league.name}</span>
                    <small>{league.member_count} {league.member_count === 1 ? 'player' : 'players'}{league.role === 'owner' ? ' · owner' : ''}</small>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="profile-card" aria-label="Join a league">
          <h2>Join with a code</h2>
          <form className="league-form" onSubmit={joinLeague}>
            <label htmlFor="join-code">Invite code</label>
            <input id="join-code" value={code} onChange={(event) => setCode(event.target.value)}
              autoCapitalize="characters" autoComplete="off" spellCheck="false" maxLength={12} placeholder="ABCD-2345" />
            <button className="account-button" type="submit" disabled={busy}>Join</button>
          </form>
        </section>

        <section className="profile-card" aria-label="Create a league">
          <h2>Create a league</h2>
          <form className="league-form" onSubmit={createLeague}>
            <label htmlFor="league-name">League name</label>
            <input id="league-name" value={name} onChange={(event) => setName(event.target.value)} maxLength={60} autoComplete="off" />
            <label htmlFor="league-words">Words</label>
            <select id="league-words" value={wordSource} onChange={(event) => setWordSource(event.target.value)}>
              <option value="" disabled>Choose…</option>
              <option value="daily">NYT word of the day</option>
              <option value="random">Random words</option>
            </select>
            <p className="league-note">Each player can only be in one league that plays the word of the day. While its series is on, they play that word in the league instead of in Daily.</p>
            <label htmlFor="league-timezone">Timezone</label>
            <select id="league-timezone" value={timezone} onChange={(event) => setTimezone(event.target.value)}>
              {zones.map((zone) => <option key={zone} value={zone}>{zone}</option>)}
            </select>
            <p className="league-note">A new hole opens at midnight here, and anyone who hasn’t finished the last one scores +3.</p>
            <label htmlFor="league-calendar">Public holidays</label>
            <select id="league-calendar" value={calendar} onChange={(event) => setCalendar(event.target.value)}>
              {calendars.map(({ code: value, name: label }) => <option key={value} value={value}>{label}</option>)}
            </select>
            <p className="league-note">May Follow Clues is on at weekends and on these holidays.</p>
            <button className="account-button" type="submit" disabled={busy}>Create league</button>
          </form>
          {message && <p role="alert">{message}</p>}
        </section>
      </>
    )
  }

  return (
    <main className="league-page">
      <h1 className="sr-only" tabIndex={-1}>Leagues</h1>
      {body}
    </main>
  )
}
