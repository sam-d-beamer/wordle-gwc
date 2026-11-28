import assert from 'node:assert/strict'
import test from 'node:test'
import { parseRoute, PLAY_MODE_KEY, readNavCollapsed, readRememberedMode, rememberMode, rememberNavCollapsed } from '../src/routes.js'

function fakeStorage(initial = {}) {
  const values = { ...initial }
  return {
    getItem: (key) => values[key] ?? null,
    setItem: (key, value) => { values[key] = String(value) },
  }
}

test('plain play opens the remembered mode and other pages ignore it', () => {
  assert.deepEqual(parseRoute('#play', 'solo'), { page: 'play', mode: 'solo', canonicalHash: 'play/solo' })
  assert.deepEqual(parseRoute('#play', 'nonsense'), { page: 'play', mode: 'practice', canonicalHash: 'play/practice' })
  assert.deepEqual(parseRoute('#profile', 'solo'), { page: 'profile', mode: null, canonicalHash: 'profile' })
})

test('an explicit play mode wins over the remembered one', () => {
  assert.equal(parseRoute('#play/leagues', 'solo').mode, 'leagues')
  assert.equal(parseRoute('#play/bogus', 'solo').mode, 'solo')
})

test('old practice and leagues links map into Play', () => {
  assert.deepEqual(parseRoute('#practice', 'solo'), { page: 'play', mode: 'practice', canonicalHash: 'play/practice' })
  assert.deepEqual(parseRoute('#leagues'), { page: 'play', mode: 'leagues', canonicalHash: 'play/leagues' })
})

test('unknown or empty hashes show Home', () => {
  assert.equal(parseRoute('').page, 'home')
  assert.equal(parseRoute('#nope/play').page, 'home')
  assert.equal(parseRoute('#leaderboards').page, 'leaderboards')
})

test('the collapsed navigation preference is stored and defaults to expanded', () => {
  const storage = fakeStorage()
  assert.equal(readNavCollapsed(storage), false)
  rememberNavCollapsed(true, storage)
  assert.equal(readNavCollapsed(storage), true)
  rememberNavCollapsed(false, storage)
  assert.equal(readNavCollapsed(storage), false)

  const blocked = { getItem() { throw new Error('blocked') }, setItem() { throw new Error('blocked') } }
  assert.equal(readNavCollapsed(blocked), false)
  assert.doesNotThrow(() => rememberNavCollapsed(true, blocked))
})

test('the last mode is stored and invalid or unavailable storage falls back to Practice', () => {
  const storage = fakeStorage()
  assert.equal(readRememberedMode(storage), 'practice')
  rememberMode('leagues', storage)
  assert.equal(readRememberedMode(storage), 'leagues')
  assert.equal(readRememberedMode(fakeStorage({ [PLAY_MODE_KEY]: 'bogus' })), 'practice')

  const blocked = { getItem() { throw new Error('blocked') }, setItem() { throw new Error('blocked') } }
  assert.equal(readRememberedMode(blocked), 'practice')
  assert.doesNotThrow(() => rememberMode('solo', blocked))
})
