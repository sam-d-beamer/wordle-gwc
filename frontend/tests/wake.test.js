import assert from 'node:assert/strict'
import test from 'node:test'
import { isPlainClick, wakeApi } from '../src/wake.js'

function fakeClock() {
  let time = 0
  return { now: () => time, sleep: async (ms) => { time += ms } }
}

test('waking retries until the API reports ready', async () => {
  const answers = [new Error('starting'), { ok: false }, { ok: true }]
  let calls = 0
  const ready = await wakeApi(async () => {
    const answer = answers[calls++]
    if (answer instanceof Error) throw answer
    return answer
  }, fakeClock())

  assert.equal(ready, true)
  assert.equal(calls, 3)
})

test('waking gives up at the deadline instead of waiting forever', async () => {
  let calls = 0
  const ready = await wakeApi(async () => { calls += 1; return { ok: false } }, { ...fakeClock(), timeoutMs: 10000, retryMs: 2000 })

  assert.equal(ready, false)
  assert.equal(calls, 5)
})

test('only a plain left click is held back while the server wakes', () => {
  const click = { button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false }
  assert.equal(isPlainClick(click), true)
  assert.equal(isPlainClick({ ...click, ctrlKey: true }), false)
  assert.equal(isPlainClick({ ...click, button: 1 }), false)
})
