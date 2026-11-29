import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { getGameKey, getKeyboardFeedback } from '../src/keyboard.js'
import {
  createHole, getHolePoints, holeDuration, MAX_GUESSES, nextHole, playKey, practiceSaveBody, scoreGuess, withWord,
} from '../src/practice.js'

const allowedWords = new Set(
  readFileSync(new URL('../src/practice-words.txt', import.meta.url), 'utf8').trim().split(/\r?\n/),
)

function press(hole, ...keys) {
  return keys.reduce((current, key) => playKey(current, key, allowedWords), hole)
}

test('exact matches reserve letters before partial matches are assigned', () => {
  assert.deepEqual(scoreGuess('allee', 'apple'), [
    'correct', 'present', 'absent', 'absent', 'correct',
  ])
  assert.deepEqual(scoreGuess('sassy', 'grass'), [
    'present', 'present', 'absent', 'correct', 'absent',
  ])
})

test('keyboard feedback keeps the strongest clue across repeated letters and later guesses', () => {
  const guesses = ['allee', 'eagle'].map((word) => ({ word, feedback: scoreGuess(word, 'apple') }))
  assert.equal(getKeyboardFeedback(guesses).e, 'correct')
  assert.equal(getKeyboardFeedback(guesses).l, 'correct')
  assert.equal(getKeyboardFeedback([...guesses].reverse()).a, 'correct')
})

test('short and unknown words do not spend guesses, and a full draft can be edited', () => {
  let hole = press(createHole('apple'), 'a', 'Enter')
  assert.match(hole.error, /five-letter/)
  hole = press(hole, 'Delete', ...'zzzzz', 'a', 'Enter')
  assert.equal(hole.draft, 'zzzzz')
  assert.equal(hole.guesses.length, 0)
  assert.match(hole.error, /dictionary/)
  hole = press(hole, 'Delete')
  assert.equal(hole.draft, 'zzzz')
  assert.equal(hole.error, '')
})

test('six guesses end a hole and the sixth guess can still solve it', () => {
  let hole = createHole('apple')
  for (let index = 0; index < MAX_GUESSES - 1; index += 1) {
    hole = press(hole, ...'eagle', 'Enter')
  }
  const win = press(hole, ...'apple', 'Enter')
  assert.equal(win.status, 'solved')
  assert.equal(getHolePoints(win.status, win.guesses.length), 2)

  const loss = press(hole, ...'eagle', 'Enter')
  assert.equal(loss.status, 'unsolved')
  assert.equal(loss.guesses.length, MAX_GUESSES)
  assert.equal(getHolePoints(loss.status, loss.guesses.length), 3)
  assert.equal(press(loss, ...'apple', 'Enter'), loss)

  const fresh = nextHole(loss.answer)
  assert.notEqual(fresh.answer, loss.answer)
  assert.equal(fresh.status, 'playing')
  assert.deepEqual(fresh.guesses, [])
})

test('solved holes score relative to four guesses and open holes have no score', () => {
  assert.deepEqual(
    [1, 2, 3, 4, 5, 6].map((attempts) => getHolePoints('solved', attempts)),
    [-3, -2, -1, 0, 1, 2],
  )
  assert.equal(getHolePoints('playing', 0), null)
})

test('physical input maps to on-screen actions and leaves shortcuts and composition alone', () => {
  assert.equal(getGameKey({ key: 'A' }), 'a')
  assert.equal(getGameKey({ key: 'Backspace' }), 'Delete')
  assert.equal(getGameKey({ key: 'Enter' }), 'Enter')
  assert.equal(getGameKey({ key: 'A', ctrlKey: true }), null)
  assert.equal(getGameKey({ key: 'A', isComposing: true }), null)
  assert.equal(getGameKey({ key: 'Tab' }), null)
})

test('each hole gets its own id and a finished hole becomes the save body the API re-scores', () => {
  const hole = press(createHole('apple'), 'p', 'a', 'p', 'e', 'r', 'Enter', 'a', 'p', 'p', 'l', 'e', 'Enter')

  assert.match(hole.id, /^[0-9a-f-]{36}$/)
  assert.notEqual(nextHole(hole.answer).id, hole.id)
  assert.equal(hole.status, 'solved')
  assert.deepEqual(practiceSaveBody(hole), {
    client_ref: hole.id, answer: 'apple', guesses: ['paper', 'apple'], duration_ms: holeDuration(hole),
  })
})

test('the clock runs from the board appearing to the last guess', () => {
  let hole = createHole('apple', { startedAt: 1000 })
  hole = playKey(playKey(hole, 'a'), 'p', allowedWords)
  for (const key of ['p', 'l', 'e']) hole = playKey(hole, key, allowedWords)
  hole = playKey(hole, 'Enter', allowedWords, 61500)

  assert.equal(hole.status, 'solved')
  assert.equal(holeDuration(hole), 60500)
  assert.equal(practiceSaveBody(hole).duration_ms, 60500)
  assert.equal(holeDuration(createHole('apple')), null)
  assert.equal(practiceSaveBody({ ...hole, finishedAt: hole.startedAt + 2 * 24 * 3600 * 1000 }).duration_ms, null)
})

test('a past NYT word replaces the fallback word only before the first guess', () => {
  const word = { answer: 'xylyl', date: '2024-03-03' }
  const fresh = withWord(createHole('apple', { startedAt: 0 }), word, 500)
  const started = press(createHole('apple'), 'p', 'a', 'p', 'e', 'r', 'Enter')

  assert.deepEqual([fresh.answer, fresh.date, fresh.startedAt], ['xylyl', '2024-03-03', 500])
  assert.equal(withWord(started, word), started)
  assert.equal(nextHole('apple', word).answer, 'xylyl')
  assert.notEqual(nextHole('apple').answer, 'apple')
  // The answer is always a valid guess, even when it's outside the Practice dictionary.
  assert.equal(press(fresh, 'x', 'y', 'l', 'y', 'l', 'Enter').status, 'solved')
})
