import { useCallback, useEffect, useRef, useState } from 'react'
import { accountRequest, apiConfigured } from './account.js'
import { GameBoard, GuessAnnouncement, Keyboard } from './GameBoard.jsx'
import { getGameKey } from './keyboard.js'
import { formatDuration } from './play.js'
import {
  createHole, getHolePoints, holeDuration, MAX_GUESSES, nextHole, playKey, practiceSaveBody, withWord,
} from './practice.js'
import practiceWords from './practice-words.txt?raw'

const allowedWords = new Set(practiceWords.trim().split(/\r?\n/))

// Practice never waits for the API. A signed-in player's finished hole is saved in the background,
// and the API recognises a retry of the same hole by its id.
function usePracticeSave(hole, account) {
  const [saves, setSaves] = useState({})
  const [retries, setRetries] = useState(0)
  const { user, expireSession } = account
  const finished = hole.status !== 'playing'
  const signedIn = Boolean(user)

  // A finished hole object never changes, so this runs once per hole (and again on Try again).
  useEffect(() => {
    if (!finished || !signedIn) return
    const controller = new AbortController()
    const record = (status) => setSaves((current) => ({ ...current, [hole.id]: status }))
    record('saving')

    accountRequest('/games/practice', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(practiceSaveBody(hole)),
      signal: controller.signal,
    })
      .then((response) => {
        if (controller.signal.aborted) return
        if (response.status === 401) {
          record('signed_out')
          expireSession()
        } else {
          record(response.ok ? 'saved' : 'error')
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) record('error')
      })
    return () => controller.abort()
  }, [finished, signedIn, hole, retries, expireSession])

  const save = saves[hole.id]
  return { save: signedIn || save === 'signed_out' ? save : undefined, retry: () => setRetries((count) => count + 1) }
}

const WORD_TIMEOUT_MS = 4000
const wordDate = new Intl.DateTimeFormat('en-AU', { dateStyle: 'long', timeZone: 'UTC' })

// A past NYT word from the API, or null if the API is unconfigured, asleep, slow or failing.
async function fetchPastWord() {
  if (!apiConfigured) return null
  try {
    const response = await accountRequest('/practice/word', { signal: AbortSignal.timeout(WORD_TIMEOUT_MS) })
    if (!response.ok) return null
    const word = await response.json()
    return /^[a-z]{5}$/.test(word?.answer) ? { answer: word.answer, date: word.date } : null
  } catch {
    return null
  }
}

// Keeps one past word ready so "Play another hole" never waits.
function usePastWords(active) {
  const ready = useRef(null)
  const pending = useRef(null)

  const prefetch = useCallback(() => {
    if (ready.current) return Promise.resolve(ready.current)
    if (pending.current) return pending.current
    pending.current = fetchPastWord().then((word) => {
      pending.current = null
      ready.current = word
      return word
    })
    return pending.current
  }, [])

  const take = useCallback(() => {
    const word = ready.current
    ready.current = null
    return word
  }, [])

  useEffect(() => {
    if (active) prefetch()
  }, [active, prefetch])

  return { prefetch, take }
}

const saveMessages = {
  saving: 'Saving to your profile…',
  saved: 'Saved to your profile.',
  signed_out: 'Sign in again to save Practice holes.',
}

export default function Practice({ active, account }) {
  const [hole, setHole] = useState(createHole)
  const finished = hole.status !== 'playing'
  const points = getHolePoints(hole.status, hole.guesses.length)
  const latestGuess = hole.guesses.at(-1)
  const { save, retry } = usePracticeSave(hole, account)
  const words = usePastWords(active)
  const holeId = hole.id

  // Swap a fallback word for a past NYT word if one arrives before the first guess, then line up the next.
  useEffect(() => {
    if (!active || hole.date) return
    let current = true
    words.prefetch()?.then(() => {
      if (!current) return
      const word = words.take()
      if (word) setHole((latest) => (latest.id === holeId ? withWord(latest, word) : latest))
      words.prefetch()
    })
    return () => { current = false }
  }, [active, hole.date, holeId, words])

  function playAnother() {
    setHole(nextHole(hole.answer, words.take()))
    words.prefetch()
  }

  useEffect(() => {
    if (!active) return

    function handleKeyDown(event) {
      if (event.defaultPrevented) return
      const key = getGameKey(event)
      if (!key) return
      if (key === 'Enter' && event.target instanceof Element && event.target.closest('button, a')) return

      event.preventDefault()
      setHole((currentHole) => playKey(currentHole, key, allowedWords))
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [active])

  let message = hole.error
  const time = formatDuration(holeDuration(hole))
  if (hole.status === 'solved') {
    message = `Solved in ${hole.guesses.length} ${hole.guesses.length === 1 ? 'guess' : 'guesses'}${time ? ` in ${time}` : ''}.`
  } else if (hole.status === 'unsolved') {
    message = `The answer was ${hole.answer.toUpperCase()}.`
  }

  return (
    <main className="practice">
      <h1 className="sr-only" tabIndex={-1}>Practice</h1>
      <div className="game-header">
        <p>Guesses left <strong>{MAX_GUESSES - hole.guesses.length}/{MAX_GUESSES}</strong></p>
      </div>

      <GameBoard guesses={hole.guesses} draft={hole.draft} />

      <div className="game-status" role="status">
        {message}
        {points !== null && <strong> {points > 0 ? '+' : ''}{points} golf points.</strong>}
        {!message && <GuessAnnouncement guess={latestGuess} />}
      </div>

      <Keyboard
        guesses={hole.guesses}
        disabled={finished}
        onKey={(key) => setHole((currentHole) => playKey(currentHole, key, allowedWords))}
      />

      {save && save !== 'error' && <p className="practice-save" role="status">{saveMessages[save]}</p>}
      {save === 'error' && (
        <p className="practice-save" role="alert">
          Couldn’t save this hole to your profile.{' '}
          <button type="button" className="link-button" onClick={retry}>Try again</button>
        </p>
      )}

      {finished && hole.date && (
        <p className="practice-save">This was the NYT word for {wordDate.format(new Date(`${hole.date}T00:00:00Z`))}.</p>
      )}

      {finished && (
        <button type="button" className="next-hole" onClick={playAnother}>
          Play another hole
        </button>
      )}

      <p className="practice-hint">Find the five-letter word from a past NYT puzzle. Four guesses is par.</p>
    </main>
  )
}

