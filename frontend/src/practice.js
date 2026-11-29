export const WORD_LENGTH = 5
export const MAX_GUESSES = 6

// Practice puzzles have their own answer pool and do not depend on a daily feed.
const answers = [
  'apple', 'cedar', 'daisy', 'frost', 'grove', 'maple', 'oasis', 'pearl',
  'quilt', 'river', 'slope', 'stork', 'trail', 'tulip', 'wheat', 'zebra',
]

// The id lets the API recognise a retried save of the same hole for a signed-in player.
export function createHole(answer = answers[Math.floor(Math.random() * answers.length)], id = crypto.randomUUID()) {
  return { id, answer, guesses: [], draft: '', error: '', status: 'playing' }
}

// What a signed-in player's finished hole sends to POST /games/practice. The API re-scores it.
export function practiceSaveBody(hole) {
  return { client_ref: hole.id, answer: hole.answer, guesses: hole.guesses.map((guess) => guess.word) }
}

export function nextHole(previousAnswer) {
  const choices = answers.filter((answer) => answer !== previousAnswer)
  return createHole(choices[Math.floor(Math.random() * choices.length)])
}

export function scoreGuess(guess, answer) {
  const feedback = Array(WORD_LENGTH).fill('absent')
  const remaining = [...answer]

  // Reserve exact matches before using any remaining letters for partial matches.
  for (let index = 0; index < WORD_LENGTH; index += 1) {
    if (guess[index] === answer[index]) {
      feedback[index] = 'correct'
      remaining[index] = null
    }
  }

  for (let index = 0; index < WORD_LENGTH; index += 1) {
    if (feedback[index] === 'correct') continue
    const match = remaining.indexOf(guess[index])
    if (match !== -1) {
      feedback[index] = 'present'
      remaining[match] = null
    }
  }

  return feedback
}

export function getHolePoints(status, attempts) {
  if (status === 'solved') return attempts - 4
  if (status === 'unsolved') return 3
  return null
}

export function playKey(hole, key, allowedWords) {
  if (hole.status !== 'playing') return hole

  if (key === 'Delete') {
    return { ...hole, draft: hole.draft.slice(0, -1), error: '' }
  }

  if (key !== 'Enter') {
    if (/^[a-z]$/.test(key) && hole.draft.length < WORD_LENGTH) {
      return { ...hole, draft: hole.draft + key, error: '' }
    }
    return hole
  }

  if (hole.draft.length !== WORD_LENGTH) {
    return { ...hole, error: 'Enter a five-letter word.' }
  }
  if (hole.draft !== hole.answer && !allowedWords.has(hole.draft)) {
    return { ...hole, error: 'That word is outside the Practice dictionary.' }
  }

  const guesses = [...hole.guesses, {
    word: hole.draft,
    feedback: scoreGuess(hole.draft, hole.answer),
  }]
  let status = 'playing'
  if (hole.draft === hole.answer) {
    status = 'solved'
  } else if (guesses.length === MAX_GUESSES) {
    status = 'unsolved'
  }

  return { ...hole, guesses, draft: '', error: '', status }
}
