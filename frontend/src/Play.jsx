import { useCallback, useEffect, useState } from 'react'
import { accountRequest } from './account.js'
import { GameBoard, GuessAnnouncement, Keyboard } from './GameBoard.jsx'
import { getGameKey } from './keyboard.js'
import { describeFinishedHole, formatDuration, formatPoints, nextDraft, PLAY_SOURCES } from './play.js'
import { errorMessage } from './leagues.js'
import Leagues from './Leagues.jsx'
import { MAX_GUESSES, WORD_LENGTH } from './practice.js'
import { Loading, SignInLink } from './Waking.jsx'

const jsonHeaders = { 'Content-Type': 'application/json' }

export default function Play({ account, source = 'daily' }) {
  const config = PLAY_SOURCES[source]
  const { user, expireSession } = account
  const userId = user?.id
  const [hole, setHole] = useState(null)
  // Daily holes belong to a date.
  const [date, setDate] = useState(null)
  // The league that plays the day's word, when the player has one in play.
  const [league, setLeague] = useState(null)
  const [draft, setDraft] = useState('')
  const [message, setMessage] = useState('')
  const [status, setStatus] = useState('loading')
  const [busy, setBusy] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const playing = hole?.status === 'in_progress'

  useEffect(() => {
    if (!userId) return
    const controller = new AbortController()

    async function loadCurrentHole() {
      try {
        const response = await accountRequest(config.loadPath, { signal: controller.signal })
        if (controller.signal.aborted) return
        if (response.status === 401) {
          expireSession()
          return
        }
        if (response.status === 503 && source === 'daily') {
          setStatus('unavailable')
          return
        }
        if (!response.ok) throw new Error('Hole request failed')
        const body = await response.json()
        if (controller.signal.aborted) return
        setHole(body.game)
        setDate(body.date ?? null)
        setLeague(body.league ?? null)
        setStatus('ready')
      } catch {
        if (!controller.signal.aborted) setStatus('error')
      }
    }

    loadCurrentHole()
    return () => controller.abort()
  }, [attempt, config, expireSession, source, userId])

  const startHole = useCallback(async () => {
    setBusy(true)
    setMessage('')
    try {
      const response = await accountRequest(config.startPath, { method: 'POST' })
      if (response.status === 401) {
        expireSession()
        return
      }
      if (response.status === 503) {
        setMessage('Today’s word isn’t available yet. Try again soon.')
        return
      }
      if (response.status === 409) {
        setMessage(errorMessage(await response.json().catch(() => null), 'You can’t play Daily today.'))
        return
      }
      if (!response.ok) throw new Error('Start request failed')
      const body = await response.json()
      setHole(body.game)
      setDate(body.date ?? null)
      setDraft('')
    } catch {
      setMessage('Could not start a hole. Check your connection and try again.')
    } finally {
      setBusy(false)
    }
  }, [config, expireSession])

  const refreshHole = useCallback(async (current) => {
    const response = await accountRequest(config.refreshPath(current))
    if (response.status === 401) {
      expireSession()
      return
    }
    if (!response.ok) throw new Error('Refresh failed')
    const body = await response.json()
    setHole(body.game)
    setDate(body.date ?? null)
    setDraft('')
  }, [config, expireSession])

  const submitGuess = useCallback(async () => {
    if (draft.length !== WORD_LENGTH) {
      setMessage('Enter a five-letter word.')
      return
    }
    setBusy(true)
    try {
      const response = await accountRequest(config.guessPath(hole, date), {
        method: 'POST',
        headers: jsonHeaders,
        body: JSON.stringify({ word: draft, guess_number: hole.guesses.length + 1 }),
      })
      if (response.status === 401) {
        expireSession()
      } else if (response.status === 422) {
        setMessage("That word isn't in the word list.")
      } else if (response.status === 409) {
        await refreshHole(hole)
        setMessage(source === 'daily'
          ? 'Your board was refreshed. If a new day has started, this is today’s word.'
          : 'Your board was out of date, so it has been refreshed.')
      } else if (!response.ok) {
        throw new Error('Guess request failed')
      } else {
        const { game } = await response.json()
        setHole(game)
        setDraft('')
        setMessage('')
      }
    } catch {
      setMessage('Could not reach the server. Your guess has not been counted, so try Enter again.')
    } finally {
      setBusy(false)
    }
  }, [config, date, draft, expireSession, hole, refreshHole, source])

  useEffect(() => {
    if (!playing || busy) return

    function handleKeyDown(event) {
      if (event.defaultPrevented) return
      const key = getGameKey(event)
      if (!key) return
      if (key === 'Enter' && event.target instanceof Element && event.target.closest('button, a')) return

      event.preventDefault()
      if (key === 'Enter') {
        submitGuess()
      } else {
        setMessage('')
        setDraft((current) => nextDraft(current, key))
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [busy, playing, submitGuess])

  function handleScreenKey(key) {
    if (!playing || busy) return
    if (key === 'Enter') {
      submitGuess()
    } else {
      setMessage('')
      setDraft((current) => nextDraft(current, key))
    }
  }

  // The day's word is played in the league, so Daily opens it.
  if (user && league && !hole) return <Leagues key={league.id} account={account} initialLeague={league.id} />

  let body
  if (account.status === 'loading' || (user && status === 'loading')) {
    body = <Loading>Loading your hole…</Loading>
  } else if (account.status === 'error') {
    body = (
      <>
        <p role="alert">Could not check your sign-in status.</p>
        <button className="next-hole" type="button" onClick={account.retry}>Retry</button>
      </>
    )
  } else if (!user) {
    body = (
      <section className="profile-card" aria-label="Sign in required">
        <h2>Sign in to save your holes</h2>
        {account.sessionExpired && <p role="status">Your session expired. Sign in again to keep playing.</p>}
        <p>Saved holes are scored by the server and appear on your Profile. You can still <a href="#play/practice">play Practice as a guest</a>.</p>
        {account.googleEnabled ? (
          <SignInLink className="account-button">Continue with Google</SignInLink>
        ) : (
          <button className="account-button" type="button" disabled>Continue with Google</button>
        )}
      </section>
    )
  } else if (status === 'unavailable') {
    body = (
      <>
        <p role="alert">Today’s word isn’t available yet. Try again soon.</p>
        <button className="next-hole" type="button" onClick={() => {
          setStatus('loading')
          setAttempt((previous) => previous + 1)
        }}>Retry</button>
      </>
    )
  } else if (status === 'error') {
    body = (
      <>
        <p role="alert">Could not load your hole.</p>
        <button className="next-hole" type="button" onClick={() => {
          setStatus('loading')
          setAttempt((previous) => previous + 1)
        }}>Retry</button>
      </>
    )
  } else if (!hole) {
    body = (
      <>
        <p className="practice-hint">{config.intro}</p>
        <button className="next-hole" type="button" onClick={startHole} disabled={busy}>{config.startLabel}</button>
        {message && <p role="alert">{message}</p>}
      </>
    )
  } else {
    const finished = !playing
    body = (
      <>
        <div className="game-header">
          <p>Guesses left <strong>{MAX_GUESSES - hole.guesses.length}/{MAX_GUESSES}</strong></p>
        </div>
        <GameBoard guesses={hole.guesses} draft={draft} />
        <div className="game-status" role="status">
          {finished ? describeFinishedHole(hole) : message}
          {finished && <strong> {formatPoints(hole.points)} golf points.</strong>}
          {finished && hole.duration_ms !== null && hole.duration_ms !== undefined && ` Time ${formatDuration(hole.duration_ms)}.`}
          {!finished && !message && <GuessAnnouncement guess={hole.guesses.at(-1)} />}
        </div>
        <Keyboard guesses={hole.guesses} disabled={finished || busy} onKey={handleScreenKey} />
        {finished && config.playAgain && (
          <>
            <button className="next-hole" type="button" onClick={startHole} disabled={busy}>Play another hole</button>
            {message && <p role="alert">{message}</p>}
          </>
        )}
        {finished && !config.playAgain && <p className="practice-save">Come back tomorrow for the next word.</p>}
        <p className="practice-hint">{config.hint}</p>
      </>
    )
  }

  return (
    <main className="practice play">
      <h1 className="sr-only" tabIndex={-1}>{config.title}</h1>
      {body}
    </main>
  )
}
