import { useEffect, useState } from 'react'
import { getGameKey, getKeyboardFeedback } from './keyboard.js'
import { createHole, getHolePoints, MAX_GUESSES, nextHole, playKey, WORD_LENGTH } from './practice.js'
import practiceWords from './practice-words.txt?raw'

const allowedWords = new Set(practiceWords.trim().split(/\r?\n/))
const keyboardRows = [
  [...'qwertyuiop'],
  [...'asdfghjkl'],
  ['Enter', ...'zxcvbnm', 'Delete'],
]
const feedbackLabels = {
  correct: 'right letter, right place',
  present: 'right letter, different place',
  absent: 'no match for this copy',
}

export default function Practice({ active }) {
  const [hole, setHole] = useState(createHole)
  const finished = hole.status !== 'playing'
  const points = getHolePoints(hole.status, hole.guesses.length)
  const keyboardFeedback = getKeyboardFeedback(hole.guesses)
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
      <h1 tabIndex={-1}>Practice</h1>
      <div className="game-header">
        <p>Guesses left <strong>{MAX_GUESSES - hole.guesses.length}/{MAX_GUESSES}</strong></p>
      </div>

      <div className="game-board" role="group" aria-label="Guess board">
        {Array.from({ length: MAX_GUESSES }, (_, row) => {
          const guess = hole.guesses[row]
          const word = guess?.word ?? (row === hole.guesses.length ? hole.draft : '')

          return Array.from({ length: WORD_LENGTH }, (_, column) => {
            const letter = word[column]
            const feedback = guess?.feedback[column]
            return (
              <div
                key={row * WORD_LENGTH + column}
                className="tile"
                data-feedback={feedback}
                aria-hidden={!letter}
              >
                {letter}
                {feedback && <span className="sr-only">, {feedbackLabels[feedback]}</span>}
              </div>
            )
          })
        })}
      </div>

      <div className="game-status" role="status">
        {message}
        {points !== null && <strong> {points > 0 ? '+' : ''}{points} golf points.</strong>}
        {!message && latestGuess && (
          <span className="sr-only">
            {Array.from(latestGuess.word, (letter, index) =>
              `${letter.toUpperCase()}, ${feedbackLabels[latestGuess.feedback[index]]}`,
            ).join('. ')}
          </span>
        )}
      </div>

      <div className="keyboard" role="group" aria-label="On-screen keyboard">
        {keyboardRows.map((row) => (
          <div className="keyboard-row" key={row[0]}>
            {row.map((key) => {
              const isLetter = key.length === 1
              const feedback = keyboardFeedback[key]
              return (
                <button
                  type="button"
                  key={key}
                  className={isLetter ? 'key' : 'key key-wide'}
                  data-feedback={feedback}
                  aria-label={feedback ? `${key.toUpperCase()}, ${feedbackLabels[feedback]}` : undefined}
                  disabled={finished}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => setHole((currentHole) => playKey(currentHole, key, allowedWords))}
                >
                  {isLetter ? key.toUpperCase() : key}
                </button>
              )
            })}
          </div>
        ))}
      </div>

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

