import { useCallback, useEffect, useState } from 'react'
import { GameBoard, GuessAnnouncement, Keyboard } from './GameBoard.jsx'
import { getGameKey } from './keyboard.js'
import { errorMessage } from './leagues.js'
import {
  holeOutcome,
  holeStakes,
  holeSubtitle,
  holeTitle,
  playerStateLabel,
  pointsText,
  resultLabel,
  seriesResult,
  startWordHint,
} from './leaguePlay.js'
import { formatDuration, formatPoints, nextDraft } from './play.js'
import { WORD_LENGTH } from './practice.js'
import { Loading } from './Waking.jsx'

const jsonHeaders = { 'Content-Type': 'application/json' }
const POLL_MS = 10000
const RECENT_HOLES = 18

function HoleScores({ hole }) {
  return (
    <>
      <p>The word was <strong>{hole.answer.toUpperCase()}</strong>. {holeOutcome(hole)}</p>
      <div className="table-scroll">
        <table className="results-table">
          <thead>
            <tr>
              <th scope="col">Player</th><th scope="col">Result</th><th scope="col">Time</th><th scope="col">Golf</th>
              <th scope="col">Skins</th><th scope="col">Speedle</th><th scope="col">Clues</th><th scope="col">Hole</th>
            </tr>
          </thead>
          <tbody>
            {hole.scores.map((score) => (
              <tr key={score.player_id}>
                <td>{score.display_name}</td>
                <td>{resultLabel(score)}</td>
                <td>{formatDuration(score.duration_ms) || '–'}</td>
                <td>{pointsText(score.golf)}</td>
                <td>{pointsText(score.skins)}</td>
                <td>{pointsText(score.speedle)}</td>
                <td>{pointsText(score.mfc)}</td>
                <td><strong>{pointsText(score.total)}</strong></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

function Standings({ view }) {
  return (
    <section aria-label="Standings">
      <h3>Standings</h3>
      <div className="table-scroll">
        <table className="results-table">
          <thead>
            <tr><th scope="col">Player</th><th scope="col">Rounds won</th><th scope="col">Round {view.round.number}</th><th scope="col">Series</th></tr>
          </thead>
          <tbody>
            {view.standings.map((row) => (
              <tr key={row.player_id} className={row.is_you ? 'is-you' : undefined}>
                <td>{row.display_name}</td>
                <td>{row.rounds_won}</td>
                <td><strong>{formatPoints(row.round_total)}</strong></td>
                <td>{formatPoints(row.series_total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="league-note">
        The lowest score wins the round, and the first to three rounds wins the series.
        {view.round.must_win_last && ' This round now ends only when the leader also wins the hole.'}
        {view.rounds.length > 0 && ` Rounds so far: ${view.rounds.map((round) => round.winner).join(', ')}.`}
      </p>
    </section>
  )
}

export default function LeagueHoles({ leagueId, isOwner, api, userId }) {
  const base = `/leagues/${leagueId}`
  const [view, setView] = useState(null)
  const [status, setStatus] = useState('loading')
  const [draft, setDraft] = useState(null)
  const [word, setWord] = useState('')
  const [message, setMessage] = useState('')
  const [confirmWord, setConfirmWord] = useState(null)
  const [busy, setBusy] = useState(false)
  const [attempt, setAttempt] = useState(0)

  const load = useCallback(async () => {
    const { ok, status: code, data } = await api(`${base}/play`)
    if (code === 401) return null
    if (!ok) throw new Error('League request failed')
    return data
  }, [api, base])

  const apply = useCallback((data) => {
    if (!data) return
    setView(data)
    setStatus('ready')
  }, [])

  useEffect(() => {
    let current = true
    load()
      .then((data) => current && apply(data))
      .catch(() => current && setStatus('error'))
    const timer = setInterval(() => {
      load().then((data) => current && apply(data)).catch(() => {})
    }, POLL_MS)
    return () => {
      current = false
      clearInterval(timer)
    }
  }, [apply, load, attempt])

  const hole = view?.hole
  const me = hole?.you
  const playing = hole?.status === 'open' && !hole.waiting_for_start_word && ['not_started', 'in_progress'].includes(me.status)
  const guessCount = me?.guesses.length ?? 0
  const shownDraft = draft ?? (guessCount === 0 && hole?.start_word ? hole.start_word : '')

  const act = useCallback(async (path, body, failure) => {
    setBusy(true)
    setMessage('')
    try {
      const { ok, status: code, data } = await api(`${base}${path}`, {
        method: 'POST',
        headers: jsonHeaders,
        body: body ? JSON.stringify(body) : undefined,
      })
      if (ok) {
        setDraft(null)
        setWord('')
        apply(data)
      } else if (code !== 401) {
        setMessage(errorMessage(data, failure))
        if (code === 409) apply(await load())
      }
    } catch {
      setMessage('Could not reach the server. Try again.')
    } finally {
      setBusy(false)
    }
  }, [api, apply, base, load])

  const sendGuess = useCallback((guess, acceptWrongStart) => {
    setConfirmWord(null)
    act(`/holes/${hole.id}/guesses`,
      { word: guess, guess_number: guessCount + 1, accept_wrong_start: acceptWrongStart }, 'That guess was not accepted.')
  }, [act, guessCount, hole])

  const submitGuess = useCallback(() => {
    if (shownDraft.length !== WORD_LENGTH) {
      setMessage('Enter a five-letter word.')
    } else if (guessCount === 0 && hole.start_word && shownDraft !== hole.start_word) {
      setConfirmWord(shownDraft)
    } else {
      sendGuess(shownDraft, false)
    }
  }, [guessCount, hole, sendGuess, shownDraft])

  const handleKey = useCallback((key) => {
    if (key === 'Enter') {
      submitGuess()
    } else {
      setMessage('')
      setConfirmWord(null)
      setDraft((current) => nextDraft(current ?? shownDraft, key))
    }
  }, [shownDraft, submitGuess])

  useEffect(() => {
    if (!playing || busy) return undefined

    function onKeyDown(event) {
      if (event.defaultPrevented) return
      const key = getGameKey(event)
      if (!key) return
      if (key === 'Enter' && event.target instanceof Element && event.target.closest('button, a, input, select, summary')) return
      if (event.target instanceof Element && event.target.closest('input, select, textarea')) return
      event.preventDefault()
      handleKey(key)
    }

    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [busy, handleKey, playing])

  if (status === 'loading') return <Loading>Loading holes…</Loading>
  if (status === 'error') {
    return (
      <>
        <p role="alert">Could not load this league’s holes.</p>
        <button className="account-button" type="button" onClick={() => { setStatus('loading'); setAttempt((n) => n + 1) }}>Retry</button>
      </>
    )
  }

  const { series } = view
  const selectorIsYou = hole?.selector.id === userId
  const past = view.history.filter(({ id }) => id !== hole?.id).slice(0, RECENT_HOLES)

  return (
    <div className="league-holes">
      <h3>{series ? `Series ${series.number}` : 'Holes'}</h3>

      {!series && <p>{isOwner ? 'Start the series once everyone has joined. A new hole then opens every day.' : 'The owner will start the series once everyone has joined.'}</p>}
      {series?.completed && <p role="status"><strong>{seriesResult(series)}</strong></p>}
      {series && !series.completed && !hole && (
        <p>{view.word_unavailable
          ? 'Today’s word isn’t available yet. Try again soon.'
          : series.starts_on > view.today
            ? 'The first hole opens at midnight, because someone has already played today’s word.'
            : 'There’s no hole today. The next one opens at midnight.'}</p>
      )}

      {hole && (
        <section aria-label={holeTitle(hole)} className="league-hole">
          <p><strong>{holeTitle(hole)}</strong> · {holeSubtitle(hole)}</p>

          {hole.status === 'open' && (
            <>
              {(hole.start_word || hole.waiting_for_start_word) && <p className="league-note">{startWordHint(hole, selectorIsYou)}</p>}
              <ul className="hole-stakes">{holeStakes(hole).map((stake) => <li key={stake}>{stake}</li>)}</ul>
            </>
          )}

          {hole.waiting_for_start_word && selectorIsYou && (
            <form className="league-form" onSubmit={(event) => {
              event.preventDefault()
              act(`/holes/${hole.id}/start-word`, { word }, 'Could not set the start word.')
            }}>
              <label htmlFor="start-word">Start word for everyone</label>
              <input id="start-word" value={word} onChange={(event) => setWord(event.target.value.toLowerCase())}
                maxLength={5} autoComplete="off" spellCheck="false" />
              <button className="account-button" type="submit" disabled={busy}>Set word</button>
            </form>
          )}

          {hole.status === 'open' && me.status === 'sitting_out' && (
            <p>{hole.kind === 'tiebreak'
              ? 'Only the players who shared the hole in one play this hole.'
              : 'You’ve already played today’s word, so you’re in from the next hole.'}</p>
          )}

          {hole.status === 'open' && !hole.waiting_for_start_word && me.status !== 'sitting_out' && (
            <div className="practice league-board">
              <GameBoard guesses={me.guesses} draft={shownDraft} />
              <div className="game-status" role="status">
                {playing
                  ? message || <GuessAnnouncement guess={me.guesses.at(-1)} />
                  : `${resultLabel(me)}. Results show when everyone has finished, or at midnight.`}
              </div>
              {confirmWord && (
                <div className="decision" role="alert">
                  <p>This hole starts with {hole.start_word.toUpperCase()}. Starting with {confirmWord.toUpperCase()} scores +3, however you finish.</p>
                  <button className="account-button" type="button" disabled={busy} onClick={() => { setConfirmWord(null); setDraft(null) }}>
                    Use {hole.start_word.toUpperCase()}
                  </button>
                  <button className="sign-out-button" type="button" disabled={busy} onClick={() => sendGuess(confirmWord, true)}>
                    Play {confirmWord.toUpperCase()} for +3
                  </button>
                </div>
              )}
              <Keyboard guesses={me.guesses} disabled={!playing || busy} onKey={handleKey} />
            </div>
          )}

          {hole.status === 'closed' ? <HoleScores hole={hole} /> : (
            <ul className="player-states">
              {hole.players.map((player) => (
                <li key={player.id}>{player.display_name}{player.is_you && ' (you)'}: {playerStateLabel(player)}</li>
              ))}
            </ul>
          )}
          {hole.status === 'closed' && !series.completed && <p className="league-note">The next hole opens at midnight.</p>}
        </section>
      )}

      {message && !playing && <p role="alert">{message}</p>}

      {view.can_start && (
        <button className="next-hole" type="button" disabled={busy}
          onClick={() => act('/series', null, 'Could not start the series.')}>
          {series ? 'Start the next series' : 'Start the series'}
        </button>
      )}

      {series && <Standings view={view} />}

      {past.length > 0 && (
        <details className="hole-breakdown">
          <summary>Past holes</summary>
          {past.map((item) => (
            <div key={item.id} className="hole-breakdown-row">
              <h4>{holeTitle(item)}</h4>
              <HoleScores hole={item} />
            </div>
          ))}
        </details>
      )}
    </div>
  )
}
