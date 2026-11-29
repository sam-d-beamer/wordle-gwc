export const WORD_LENGTH = 5
export const MAX_GUESSES = 6

// Practice normally plays a past NYT word from the API. These words are the fallback, so Practice
// still starts instantly when the API is asleep, unreachable or not configured.
const answers = [
  'apple', 'cedar', 'daisy', 'frost', 'grove', 'maple', 'oasis', 'pearl',
  'quilt', 'river', 'slope', 'stork', 'trail', 'tulip', 'wheat', 'zebra',
]

const MAX_SAVED_MS = 24 * 60 * 60 * 1000

// The id lets the API recognise a retried save of the same hole for a signed-in player.
// `date` is the NYT day the word comes from (null for a fallback word). The clock starts with the board.
export function createHole(
  answer = answers[Math.floor(Math.random() * answers.length)],
  { id = crypto.randomUUID(), date = null, startedAt = Date.now() } = {},
) {
  return { id, answer, date, startedAt, finishedAt: null, guesses: [], draft: '', error: '', status: 'playing' }
}

// A past NYT word that arrives after the board appeared replaces the fallback word, but only before the
// first guess, so nobody's game changes under them. The clock restarts with the new word.
export function withWord(hole, word, now = Date.now()) {
  if (!word || hole.guesses.length > 0 || hole.status !== 'playing') return hole
  return { ...hole, answer: word.answer, date: word.date, startedAt: now }
}

export function holeDuration(hole) {
  if (hole.finishedAt === null || hole.startedAt === null) return null
  return Math.max(0, Math.round(hole.finishedAt - hole.startedAt))
}

// What a signed-in player's finished hole sends to POST /games/practice. The API re-scores it.
export function practiceSaveBody(hole) {
  const duration = holeDuration(hole)
  return {
    client_ref: hole.id,
    answer: hole.answer,
    guesses: hole.guesses.map((guess) => guess.word),
    duration_ms: duration !== null && duration <= MAX_SAVED_MS ? duration : null,
  }
}

export function nextHole(previousAnswer, word = null) {
  if (word) return createHole(word.answer, { date: word.date })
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

export function playKey(hole, key, allowedWords, now = Date.now()) {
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

  return { ...hole, guesses, draft: '', error: '', status, finishedAt: status === 'playing' ? null : now }
}
