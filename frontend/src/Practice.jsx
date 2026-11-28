import { useEffect, useState } from 'react'
import { GameBoard, GuessAnnouncement, Keyboard } from './GameBoard.jsx'
import { getGameKey } from './keyboard.js'
import { createHole, getHolePoints, MAX_GUESSES, nextHole, playKey } from './practice.js'
import practiceWords from './practice-words.txt?raw'

const allowedWords = new Set(practiceWords.trim().split(/\r?\n/))

export default function Practice({ active }) {
  const [hole, setHole] = useState(createHole)
  const finished = hole.status !== 'playing'
  const points = getHolePoints(hole.status, hole.guesses.length)
  const latestGuess = hole.guesses.at(-1)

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
  if (hole.status === 'solved') {
    message = `Solved in ${hole.guesses.length} ${hole.guesses.length === 1 ? 'guess' : 'guesses'}.`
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

      {finished && (
        <button
          type="button"
          className="next-hole"
          onClick={() => setHole(nextHole(hole.answer))}
        >
          Play another hole
        </button>
      )}

      <p className="practice-hint">Find the five-letter word. Four guesses is par.</p>
    </main>
  )
}

