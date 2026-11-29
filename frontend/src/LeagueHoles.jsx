import { useCallback, useEffect, useState } from 'react'
import { GameBoard, GuessAnnouncement, Keyboard } from './GameBoard.jsx'
import { getGameKey } from './keyboard.js'
import { errorMessage } from './leagues.js'
import {
  componentText,
  leaderNames,
  playerStateLabel,
  ruleLabel,
  skinsJackpotText,
  startingWordHint,
} from './leaguePlay.js'
import { formatPoints, nextDraft } from './play.js'
import { WORD_LENGTH } from './practice.js'
import { Loading } from './Waking.jsx'

const jsonHeaders = { 'Content-Type': 'application/json' }
const POLL_MS = 10000

function Standings({ standings }) {
  const leaders = leaderNames(standings)
  return (
    <section aria-label="Standings">
      <h3>Standings {standings.provisional && <span className="badge">Provisional</span>}</h3>
      <table className="results-table">
        <thead>
          <tr><th scope="col">Player</th><th scope="col">Golf</th><th scope="col">Skins</th><th scope="col">Total</th></tr>
        </thead>
        <tbody>
          {standings.standings.map((row) => (
            <tr key={row.player_id}>
              <td>{row.display_name}{leaders.includes(row.display_name) && ' ★'}</td>
              <td>{formatPoints(row.golf)}</td>
              <td>{formatPoints(row.skins)}</td>
              <td><strong>{formatPoints(row.total)}</strong></td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="league-note">{standings.scoring_note} Lower totals are better. ★ marks the current lowest total, not a round winner.</p>
      {standings.holes.length > 0 && (
        <details className="hole-breakdown">
          <summary>Hole by hole</summary>
          {standings.holes.map((hole) => (
            <div key={hole.number} className="hole-breakdown-row">
              <h4>
                Hole {hole.number}
                {hole.provisional && <span className="badge"> Provisional</span>}
                {hole.needs_decision && <span className="badge"> Needs a decision</span>}
              </h4>
              <p>Skins jackpot {skinsJackpotText(hole.skins_value)}. Speedle {hole.speedle_eligible ? 'eligible' : 'not eligible'}, MFC {hole.mfc_eligible ? 'eligible' : 'not eligible'}{hole.hmo_eligible ? ', HMO available' : ''}.</p>
              <table className="results-table">
                <thead>
                  <tr><th scope="col">Player</th><th scope="col">Golf</th><th scope="col">Skins</th><th scope="col">Speedle</th><th scope="col">MFC</th></tr>
                </thead>
                <tbody>
                  {standings.members.filter((member) => hole.players[member.id]).map((member) => {
                    const entry = hole.players[member.id]
                    return (
                      <tr key={member.id}>
                        <td>{member.name}</td>
                        <td>{componentText(entry.golf)}</td>
                        <td>{componentText(entry.skins)}</td>
                        <td>{componentText(entry.speedle)}</td>
                        <td>{componentText(entry.mfc)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          ))}
        </details>
      )}
    </section>
  )
}

export default function LeagueHoles({ leagueId, isOwner, api, userId }) {
  const base = `/leagues/${leagueId}`
  const [listing, setListing] = useState(null)
  const [hole, setHole] = useState(null)
  const [standings, setStandings] = useState(null)
  const [status, setStatus] = useState('loading')
  const [draft, setDraft] = useState(null)
  const [word, setWord] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [attempt, setAttempt] = useState(0)

  const fetchAll = useCallback(async () => {
    const [holes, table] = await Promise.all([api(`${base}/holes`), api(`${base}/standings`)])
    if (holes.status === 401 || table.status === 401) return null
    if (!holes.ok || !table.ok) throw new Error('League request failed')
    const number = holes.data.current_hole ?? holes.data.holes[0]?.number ?? null
    const detail = number === null ? null : await api(`${base}/holes/${number}`)
    if (detail && !detail.ok) throw new Error('Hole request failed')
    return { listing: holes.data, standings: table.data, hole: detail ? detail.data.hole : null }
  }, [api, base])

  const apply = useCallback((data) => {
    if (!data) return
    setListing(data.listing)
    setStandings(data.standings)
    setHole(data.hole)
    setStatus('ready')
  }, [])

  useEffect(() => {
    let current = true
    fetchAll()
      .then((data) => current && apply(data))
      .catch(() => current && setStatus('error'))
    const timer = setInterval(() => {
      fetchAll().then((data) => current && apply(data)).catch(() => {})
    }, POLL_MS)
    return () => {
      current = false
      clearInterval(timer)
    }
  }, [apply, fetchAll, attempt])

  const me = hole?.you
  const playing = hole?.status === 'open' && !hole.waiting_for_common_word && me && ['not_started', 'in_progress'].includes(me.status)
  const guessCount = me?.guesses.length ?? 0
  const shownDraft = draft ?? (guessCount === 0 && hole?.common_word ? hole.common_word : '')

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
        apply(await fetchAll())
      } else if (code === 409) {
        setMessage(errorMessage(data, failure))
        apply(await fetchAll())
      } else if (code !== 401) {
        setMessage(errorMessage(data, failure))
      }
    } catch {
      setMessage('Could not reach the server. Nothing was changed, so try again.')
    } finally {
      setBusy(false)
    }
  }, [api, apply, base, fetchAll])

  const submitGuess = useCallback(() => {
    if (shownDraft.length !== WORD_LENGTH) {
      setMessage('Enter a five-letter word.')
      return
    }
    act(`/holes/${hole.number}/guesses`, { word: shownDraft, guess_number: guessCount + 1 }, 'That guess was not accepted.')
  }, [act, guessCount, hole, shownDraft])

  const handleKey = useCallback((key) => {
    if (key === 'Enter') {
      submitGuess()
    } else {
      setMessage('')
      setDraft((current) => nextDraft(current ?? shownDraft, key))
    }
  }, [shownDraft, submitGuess])

  useEffect(() => {
    if (!playing || busy) return undefined

    function onKeyDown(event) {
      if (event.defaultPrevented) return
      const key = getGameKey(event)
      if (!key) return
      if (key === 'Enter' && event.target instanceof Element && event.target.closest('button, a, input, select')) return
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

  const selectorIsYou = hole?.selector.id === userId
  const finishedWaiting = hole?.status === 'open' && me && !['not_started', 'in_progress'].includes(me.status)
  const next = listing.next_hole

  return (
    <div className="league-holes">
      <h3>Holes</h3>

      {hole ? (
        <section aria-label={`Hole ${hole.number}`} className="league-hole">
          <p>
            <strong>Hole {hole.number}</strong> · Phase {hole.phase} · {ruleLabel(hole.starting_word_rule)}
            {hole.status === 'closed' && ' · Closed'}
          </p>
          <p className="league-note">
            {hole.status === 'open' && startingWordHint(hole, selectorIsYou)}
            {hole.status === 'open' && hole.speedle_eligible && ' Speedle hole.'}
            {hole.status === 'open' && hole.mfc_eligible && ' MFC hole.'}
          </p>

          {hole.status === 'open' && hole.waiting_for_common_word && selectorIsYou && (
            <form className="league-form" onSubmit={(event) => {
              event.preventDefault()
              act(`/holes/${hole.number}/common-word`, { word }, 'Could not set the starting word.')
            }}>
              <label htmlFor="common-word">Starting word for everyone</label>
              <input id="common-word" value={word} onChange={(event) => setWord(event.target.value.toLowerCase())}
                maxLength={5} autoComplete="off" spellCheck="false" />
              <button className="account-button" type="submit" disabled={busy}>Set word</button>
            </form>
          )}

          {hole.status === 'open' && !hole.waiting_for_common_word && me && (
            <div className="practice league-board">
              <GameBoard guesses={me.guesses} draft={shownDraft} />
              <div className="game-status" role="status">
                {finishedWaiting
                  ? (me.status === 'solved'
                    ? `Solved in ${me.attempts}. ${formatPoints(me.points)} golf points.`
                    : `Hole finished. ${formatPoints(me.points)} golf points.`)
                  : message}
                {!finishedWaiting && !message && <GuessAnnouncement guess={me.guesses.at(-1)} />}
              </div>
              <Keyboard guesses={me.guesses} disabled={!playing || busy} onKey={handleKey} />
            </div>
          )}

          {message && (finishedWaiting || hole.waiting_for_common_word || hole.status !== 'open') && <p role="alert">{message}</p>}

          <ul className="player-states">
            {hole.players.map((player) => (
              <li key={player.id}>
                {player.display_name}{player.is_you && ' (you)'}: {hole.status === 'closed' && player.state === 'not_started' ? 'Joined after this hole' : playerStateLabel(player)}
                {hole.status === 'closed' && player.points !== undefined && ` (${formatPoints(player.points)})`}
              </li>
            ))}
          </ul>

          {hole.status === 'closed' && (
            <p>
              The word was <strong>{hole.answer.toUpperCase()}</strong>.{' '}
              {hole.outcome.kind === 'WINNER' && `Skins go to ${hole.players.find((p) => p.id === hole.outcome.player_id)?.display_name ?? 'a former member'}.`}
              {hole.outcome.kind === 'TIE' && 'No outright winner, so the Skins jackpot carries over.'}
              {hole.outcome.kind === 'PENDING' && 'Level on guesses: the Skins are waiting for a decision.'}
              {hole.decision?.note && ` Note: ${hole.decision.note}`}
            </p>
          )}

          {hole.needs_decision && isOwner && (
            <div className="decision">
              <p className="league-note">Your league hasn’t decided how level finishes are settled, so you choose. Your choice is recorded.</p>
              {hole.tied_player_ids.map((id) => (
                <button key={id} className="account-button" type="button" disabled={busy}
                  onClick={() => act(`/holes/${hole.number}/adjudicate`, { outcome: 'WINNER', player_id: id }, 'Could not record that decision.')}>
                  Skins to {hole.players.find((p) => p.id === id)?.display_name}
                </button>
              ))}
              <button className="account-button" type="button" disabled={busy}
                onClick={() => act(`/holes/${hole.number}/adjudicate`, { outcome: 'TIE' }, 'Could not record that decision.')}>
                Call it a tie
              </button>
            </div>
          )}
          {hole.needs_decision && !isOwner && <p className="league-note">Waiting for the league owner to decide the Skins.</p>}

          {hole.status === 'open' && isOwner && (
            <button className="sign-out-button" type="button" disabled={busy}
              onClick={() => act(`/holes/${hole.number}/close`, null, 'Could not close the hole.')}>
              Close hole now (unfinished players score +3)
            </button>
          )}
        </section>
      ) : (
        <p>No holes yet.{isOwner ? ' Open the first one when everyone has joined.' : ' The owner will open the first hole.'}</p>
      )}

      {listing.can_open && (
        <button className="next-hole" type="button" disabled={busy}
          onClick={() => act('/holes', null, 'Could not open the hole.')}>
          Open hole {next.number} ({ruleLabel(next.starting_word_rule)})
        </button>
      )}

      {standings && <Standings standings={standings} />}
    </div>
  )
}
