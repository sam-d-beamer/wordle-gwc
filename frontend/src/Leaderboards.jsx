import { useEffect, useState } from 'react'
import { accountRequest } from './account.js'
import { BOARD_COLUMNS, boardPath, formatAverage, OVERALL, sortBoard } from './leaderboards.js'
import { formatDuration, formatPoints } from './play.js'
import { Loading, SignInLink } from './Waking.jsx'

const todayFormat = new Intl.DateTimeFormat('en-AU', { dateStyle: 'long', timeZone: 'UTC' })

function cellText(key, value) {
  if (value === null || value === undefined) return '–'
  if (key === 'average') return formatAverage(value)
  if (key === 'points' || key === 'best_points') return formatPoints(value)
  if (key === 'fastest_solve_ms') return formatDuration(value)
  return value
}

function TodayDaily({ today }) {
  const date = todayFormat.format(new Date(`${today.date}T00:00:00Z`))
  return (
    <section className="profile-card" aria-label="Today's Daily">
      <h2>Today’s Daily</h2>
      <p className="league-note">{date}. Fewest guesses first, then fastest.</p>
      {today.results.length === 0 ? (
        <p>Nobody has finished today’s word yet. <a href="#play/daily">Play it now</a>.</p>
      ) : (
        <ol className="today-results">
          {today.results.map((row) => (
            <li key={row.player_id} className={row.is_you ? 'is-you' : undefined}>
              <span>{row.display_name}{row.is_you && ' (you)'}</span>
              <span>{row.status === 'solved' ? `${row.attempts}/6` : 'X/6'}</span>
              <span>{formatDuration(row.duration_ms)}</span>
              <strong>{formatPoints(row.points)}</strong>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

function Board({ board }) {
  const [sortKey, setSortKey] = useState('points')
  const rows = sortBoard(board.players, sortKey)
  const counted = board.scope === OVERALL
    ? 'Counts Daily, Solo and League holes. Practice isn’t counted.'
    : 'Counts this league’s holes for current members.'

  return (
    <section className="profile-card" aria-label="Leaderboard">
      <h2>{board.scope === OVERALL ? 'All players' : board.league.name}</h2>
      <p className="league-note">{counted} Lower points are better. Select a column to rank by it.</p>
      {rows.length === 0 ? (
        <p>No finished holes yet.</p>
      ) : (
        <div className="table-scroll">
          <table className="results-table leaderboard-table">
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">Player</th>
                {BOARD_COLUMNS.map((column) => (
                  <th key={column.key} scope="col" aria-sort={sortKey === column.key ? (column.lowerIsBetter ? 'ascending' : 'descending') : undefined}>
                    <button type="button" className="sort-button" title={column.title} onClick={() => setSortKey(column.key)}>
                      {column.label}{sortKey === column.key && ' ▾'}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={row.player_id} className={row.is_you ? 'is-you' : undefined}>
                  <td>{row.holes ? index + 1 : ''}</td>
                  <td>{row.display_name}{row.is_you && ' (you)'}</td>
                  {BOARD_COLUMNS.map((column) => <td key={column.key}>{cellText(column.key, row[column.key])}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function SignedInBoards({ onSessionExpired }) {
  const [leagues, setLeagues] = useState([])
  const [scope, setScope] = useState(OVERALL)
  const [board, setBoard] = useState(null)
  const [status, setStatus] = useState('loading')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    accountRequest('/leagues', { signal: controller.signal })
      .then((response) => (response.ok ? response.json() : { leagues: [] }))
      .then((data) => { if (!controller.signal.aborted) setLeagues(data.leagues ?? []) })
      .catch(() => {})
    return () => controller.abort()
  }, [])

  useEffect(() => {
    const controller = new AbortController()

    async function load() {
      try {
        const response = await accountRequest(boardPath(scope), { signal: controller.signal })
        if (controller.signal.aborted) return
        if (response.status === 401) {
          onSessionExpired()
          return
        }
        if (response.status === 404) {
          setScope(OVERALL)
          return
        }
        if (!response.ok) throw new Error('Leaderboard request failed')
        const data = await response.json()
        if (controller.signal.aborted) return
        setBoard(data)
        setStatus('ready')
      } catch {
        if (!controller.signal.aborted) setStatus('error')
      }
    }

    load()
    return () => controller.abort()
  }, [attempt, onSessionExpired, scope])

  function choose(next) {
    setStatus('loading')
    setScope(next)
  }

  return (
    <>
      <div className="board-scope">
        <label htmlFor="board-scope">Leaderboard</label>
        <select id="board-scope" value={scope} onChange={(event) => choose(event.target.value)}>
          <option value={OVERALL}>Overall</option>
          {leagues.map((league) => <option key={league.id} value={league.id}>{league.name}</option>)}
        </select>
      </div>
      {status === 'loading' && <Loading>Loading the leaderboard…</Loading>}
      {status === 'error' && (
        <>
          <p role="alert">Could not load the leaderboard.</p>
          <button className="account-button" type="button" onClick={() => {
            setStatus('loading')
            setAttempt((previous) => previous + 1)
          }}>Retry</button>
        </>
      )}
      {status === 'ready' && board && (
        <>
          {board.scope === OVERALL && board.today && <TodayDaily today={board.today} />}
          <Board key={boardPath(scope)} board={board} />
        </>
      )}
    </>
  )
}

export default function Leaderboards({ account }) {
  return (
    <main className="profile-page leaderboard-page">
      <h1 tabIndex={-1}>Leaderboards</h1>
      {account.status === 'loading' && <Loading>Checking your sign-in status…</Loading>}
      {account.status === 'error' && (
        <>
          <p role="alert">Could not check your sign-in status.</p>
          <button className="account-button" type="button" onClick={account.retry}>Retry</button>
        </>
      )}
      {account.user && <SignedInBoards key={account.user.id} onSessionExpired={account.expireSession} />}
      {!account.user && (account.status === 'ready' || account.status === 'unconfigured') && (
        <section className="profile-card" aria-label="Sign in required">
          <h2>Sign in to see the leaderboards</h2>
          {account.sessionExpired && <p role="status">Your session expired. Sign in again to see the leaderboards.</p>}
          <p>Leaderboards rank signed-in players by their saved holes. You can still <a href="#play/practice">play Practice as a guest</a>.</p>
          {account.googleEnabled ? (
            <SignInLink className="account-button">Continue with Google</SignInLink>
          ) : (
            <button className="account-button" type="button" disabled>Continue with Google</button>
          )}
        </section>
      )}
    </main>
  )
}
