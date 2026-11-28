import assert from 'node:assert/strict'
import test from 'node:test'
import { DEFAULT_TIMEZONE, errorMessage, formatJoinCode, isJoinCode, normalizeJoinCode, timezoneOptions } from '../src/leagues.js'

test('join codes are shown in two groups and typed forgivingly', () => {
  assert.equal(formatJoinCode('ABCD2345'), 'ABCD-2345')
  assert.equal(formatJoinCode('short'), 'short')
  assert.equal(normalizeJoinCode(' abcd-2345 '), 'ABCD2345')
})

test('only well-formed codes are sent to the server', () => {
  assert.equal(isJoinCode('abcd-2345'), true)
  assert.equal(isJoinCode('ABCD234'), false)
  assert.equal(isJoinCode('ABCD23451'), false)
  assert.equal(isJoinCode('ABCD-234!'), false)
  assert.equal(isJoinCode('ABCD-2340'), false)
  assert.equal(isJoinCode('ABCD-234I'), false)
})

test('server messages are shown only when they are plain strings', () => {
  assert.equal(errorMessage({ detail: 'That league is full.' }, 'fallback'), 'That league is full.')
  assert.equal(errorMessage({ detail: [{ msg: 'bad' }] }, 'fallback'), 'fallback')
  assert.equal(errorMessage(null, 'fallback'), 'fallback')
})

test('the timezone list always offers the default zone first when missing', () => {
  assert.deepEqual(timezoneOptions(['Europe/London', 'Asia/Tokyo']), [DEFAULT_TIMEZONE, 'Europe/London', 'Asia/Tokyo'])
  assert.deepEqual(timezoneOptions(['Asia/Tokyo', DEFAULT_TIMEZONE]), ['Asia/Tokyo', DEFAULT_TIMEZONE])
  assert.deepEqual(timezoneOptions([]), [DEFAULT_TIMEZONE])
  assert.deepEqual(timezoneOptions(null), [DEFAULT_TIMEZONE])
})
