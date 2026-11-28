import { getKeyboardFeedback } from './keyboard.js'
import { MAX_GUESSES, WORD_LENGTH } from './practice.js'

const feedbackLabels = {
  correct: 'right letter, right place',
  present: 'right letter, different place',
  absent: 'no match for this copy',
}

const keyboardRows = [
  [...'qwertyuiop'],
  [...'asdfghjkl'],
  ['Enter', ...'zxcvbnm', 'Delete'],
]

export function GameBoard({ guesses, draft }) {
  return (
    <div className="game-board" role="group" aria-label="Guess board">
      {Array.from({ length: MAX_GUESSES }, (_, row) => {
        const guess = guesses[row]
        const word = guess?.word ?? (row === guesses.length ? draft : '')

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
  )
}

export function GuessAnnouncement({ guess }) {
  if (!guess) return null
  return (
    <span className="sr-only">
      {Array.from(guess.word, (letter, index) =>
        `${letter.toUpperCase()}, ${feedbackLabels[guess.feedback[index]]}`,
      ).join('. ')}
    </span>
  )
}

export function Keyboard({ guesses, disabled, onKey }) {
  const keyboardFeedback = getKeyboardFeedback(guesses)

  return (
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
                disabled={disabled}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => onKey(key)}
              >
                {isLetter ? key.toUpperCase() : key}
              </button>
            )
          })}
        </div>
      ))}
    </div>
  )
}
