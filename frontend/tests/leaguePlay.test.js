import assert from 'node:assert/strict'
import test from 'node:test'
import { componentText, leaderNames, playerStateLabel, ruleLabel, skinsJackpotText, startingWordHint } from '../src/leaguePlay.js'

const selector = { id: 'a', display_name: 'Ann' }

test('the starting word hint follows the hole rule and who the selector is', () => {
  const waiting = { starting_word_rule: 'PICK_COMMON', common_word: null, selector }
  assert.equal(startingWordHint(waiting, true), 'You pick the starting word for everyone.')
  assert.equal(startingWordHint(waiting, false), 'Waiting for Ann to pick the starting word.')
  assert.equal(startingWordHint({ ...waiting, common_word: 'crane' }, false), 'Everyone starts with CRANE.')
  assert.equal(startingWordHint({ starting_word_rule: 'PICK_OWN', selector }, false), 'Pick your own starting word.')
  assert.equal(
    startingWordHint({ starting_word_rule: 'LAST_WORD_FIRST', rule_note: 'Not enforced.', selector }, false),
    'Not enforced.',
  )
})

test('rules and player progress get readable labels', () => {
  assert.equal(ruleLabel('PICK_COMMON'), 'Common word')
  assert.equal(ruleLabel('SOMETHING_NEW'), 'SOMETHING_NEW')
  assert.equal(playerStateLabel({ state: 'playing' }), 'Playing')
  assert.equal(playerStateLabel({ state: 'finished', status: 'solved', attempts: 3 }), 'Solved in 3')
  assert.equal(playerStateLabel({ state: 'finished', status: 'dnf' }), 'Did not finish')
  assert.equal(playerStateLabel({ state: 'finished', status: 'unsolved' }), 'Not solved')
})

test('undecided components show as pending, never as zero', () => {
  assert.equal(componentText(null), 'Pending')
  assert.equal(componentText(undefined), 'Pending')
  assert.equal(componentText(0), '0')
  assert.equal(componentText(-2), '-2')
  assert.equal(skinsJackpotText(null), 'Pending a decision')
  assert.equal(skinsJackpotText(-3), '-3')
})

test('leaders are shown by name', () => {
  const standings = { standings: [{ player_id: 'a', display_name: 'Ann' }, { player_id: 'b', display_name: 'Bo' }], leaders: ['b', 'zz'] }
  assert.deepEqual(leaderNames(standings), ['Bo'])
})
