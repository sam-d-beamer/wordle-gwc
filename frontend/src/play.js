import { WORD_LENGTH } from './practice.js'

// Solo and Daily are both server-scored holes on the same screen; only their endpoints and wording differ.
export const PLAY_SOURCES = {
  solo: {
    title: 'Solo',
    loadPath: '/games/current',
    startPath: '/games',
    refreshPath: (hole) => `/games/${hole.id}`,
    guessPath: (hole) => `/games/${hole.id}/guesses`,
    intro: 'Play a hole that is saved to your Profile. The server picks the word and scores every guess.',
    startLabel: 'Start a hole',
    playAgain: true,
    hint: 'Four guesses is par. This hole is saved to your Profile when it ends.',
  },
  daily: {
    title: 'Daily',
    loadPath: '/daily',
    startPath: '/daily',
    refreshPath: () => '/daily',
    guessPath: (hole, date) => `/daily/${date}/guesses`,
    intro: "Play today's word. Everyone gets the same word and one go at it each day.",
    startLabel: "Play today's word",
    playAgain: false,
    hint: 'Four guesses is par. A new word arrives at midnight Sydney time.',
  },
}

export function nextDraft(draft, key) {
  if (key === 'Delete') return draft.slice(0, -1)
  if (/^[a-z]$/.test(key) && draft.length < WORD_LENGTH) return draft + key
  return draft
}

// 83400 -> "1:23". Hole times are shown to the second.
export function formatDuration(ms) {
  if (ms === null || ms === undefined) return ''
  const seconds = Math.round(ms / 1000)
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  const rest = String(seconds % 60).padStart(2, '0')
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`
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
