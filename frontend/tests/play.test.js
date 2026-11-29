import assert from 'node:assert/strict'
import test from 'node:test'
import { describeFinishedHole, formatDuration, formatPoints, nextDraft, PLAY_SOURCES } from '../src/play.js'

test('the draft accepts up to five letters and can be edited', () => {
  assert.equal(nextDraft('', 'c'), 'c')
  assert.equal(nextDraft('cran', 'e'), 'crane')
  assert.equal(nextDraft('crane', 's'), 'crane')
  assert.equal(nextDraft('crane', 'Delete'), 'cran')
  assert.equal(nextDraft('', 'Delete'), '')
  assert.equal(nextDraft('cr', 'Enter'), 'cr')
  assert.equal(nextDraft('cr', '1'), 'cr')
})

test('golf points are signed like the Practice scoreboard', () => {
  assert.deepEqual([-3, 0, 1, 3].map(formatPoints), ['-3', '0', '+1', '+3'])
})

test('a finished hole is described from the server result', () => {
  const guesses = [{ word: 'about' }, { word: 'crane' }]
  assert.equal(describeFinishedHole({ status: 'solved', guesses, answer: 'crane' }), 'Solved in 2 guesses.')
  assert.equal(describeFinishedHole({ status: 'solved', guesses: [guesses[0]], answer: 'about' }), 'Solved in 1 guess.')
  assert.equal(describeFinishedHole({ status: 'unsolved', guesses, answer: 'crane' }), 'The answer was CRANE.')
  assert.equal(describeFinishedHole({ status: 'in_progress', guesses, answer: null }), '')
})

test('solo and daily holes use their own endpoints', () => {
  const hole = { id: 'abc' }
  assert.equal(PLAY_SOURCES.solo.guessPath(hole), '/games/abc/guesses')
  assert.equal(PLAY_SOURCES.solo.refreshPath(hole), '/games/abc')
  assert.equal(PLAY_SOURCES.daily.guessPath(hole, '2026-11-29'), '/daily/2026-11-29/guesses')
  assert.equal(PLAY_SOURCES.daily.refreshPath(hole), '/daily')
  assert.equal(PLAY_SOURCES.daily.playAgain, false)
})

test('hole times read as minutes and seconds', () => {
  assert.equal(formatDuration(83400), '1:23')
  assert.equal(formatDuration(4000), '0:04')
  assert.equal(formatDuration(3723000), '1:02:03')
  assert.equal(formatDuration(null), '')
})
