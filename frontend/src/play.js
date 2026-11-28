import { WORD_LENGTH } from './practice.js'

export function nextDraft(draft, key) {
  if (key === 'Delete') return draft.slice(0, -1)
  if (/^[a-z]$/.test(key) && draft.length < WORD_LENGTH) return draft + key
  return draft
}

export function formatPoints(points) {
  return `${points > 0 ? '+' : ''}${points}`
}

export function describeFinishedHole(hole) {
  if (hole.status === 'solved') {
    const guesses = hole.guesses.length
    return `Solved in ${guesses} ${guesses === 1 ? 'guess' : 'guesses'}.`
  }
  if (hole.status === 'unsolved') return `The answer was ${hole.answer.toUpperCase()}.`
  return ''
}
