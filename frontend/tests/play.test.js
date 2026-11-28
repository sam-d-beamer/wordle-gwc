import assert from 'node:assert/strict'
import test from 'node:test'
import { describeFinishedHole, formatPoints, nextDraft } from '../src/play.js'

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
