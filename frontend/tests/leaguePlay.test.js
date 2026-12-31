import assert from 'node:assert/strict'
import test from 'node:test'
import { holeOutcome, holeStakes, holeSubtitle, holeTitle, playerStateLabel, pointsText, resultLabel, seriesResult, startWordHint } from '../src/leaguePlay.js'

const hole = {
  kind: 'normal', round_number: 2, number: 4, phase: 2, final_phase: false, starting_word_rule: 'PICK_COMMON', start_word: null,
  waiting_for_start_word: true, selector: { id: 'a', display_name: 'Ann' }, skins_value: -3, speedle: false, mfc_value: 0,
  hail_mary: false, winner_id: null, scores: [],
}
const tiebreak = { ...hole, kind: 'tiebreak', waiting_for_start_word: false }

test('holes are named by round, phase and start-word rule', () => {
  assert.equal(holeTitle(hole), 'Round 2, hole 4')
  assert.equal(holeSubtitle(hole), 'Phase 2 · Common start word')
  assert.equal(holeSubtitle({ ...hole, final_phase: true, starting_word_rule: 'PICK_OWN' }), 'Phinal Phase Phrenzy · Pick your own start word')
  assert.equal(holeTitle(tiebreak), 'Tiebreaker hole')
})

test('the start word hint covers waiting, required and free choices', () => {
  assert.equal(startWordHint(hole, true), 'You pick the start word for everyone.')
  assert.equal(startWordHint(hole, false), 'Waiting for Ann to pick the start word.')
  assert.equal(startWordHint({ ...hole, start_word: 'crane' }, false), 'Start with CRANE. Any other start word scores +3.')
  assert.equal(startWordHint(tiebreak, false), 'Pick your own start word.')
})

test('only the bonuses on offer are listed', () => {
  assert.equal(holeStakes(hole).length, 1)
  assert.match(holeStakes(hole)[0], /^Skins: -3 /)
  const all = holeStakes({ ...hole, speedle: true, mfc_value: -2, hail_mary: true })
  assert.deepEqual(all.map((line) => line.split(':')[0]), ['Skins', 'Speedle', 'May Follow Clues', 'Hail Mary'])
  assert.match(all[2], /-2/)
  assert.equal(holeStakes(tiebreak).length, 1)
})

test('results and progress get readable labels', () => {
  assert.equal(playerStateLabel({ state: 'sitting_out' }), 'Sitting this one out')
  assert.equal(resultLabel({ status: 'solved', attempts: 3 }), 'Solved in 3')
  assert.equal(resultLabel({ status: 'solved', attempts: 3, wrong_start: true }), 'Wrong start word')
  assert.equal(resultLabel({ status: 'dnf' }), 'Did not finish')
  assert.equal(resultLabel({ status: 'unsolved' }), 'Not solved')
  assert.deepEqual([pointsText(0), pointsText(3), pointsText(-2), pointsText(null)], ['0', '+3', '-2', '–'])
})

test('hole and series outcomes name the winner', () => {
  const scores = [{ player_id: 'a', display_name: 'Ann', hail_mary: 1 }]
  assert.equal(holeOutcome(hole), 'No clear winner, so the skins carry over.')
  assert.equal(holeOutcome({ ...hole, winner_id: 'a', scores }), 'Ann won the hole and the skins.')
  assert.equal(holeOutcome({ ...hole, winner_id: 'a', scores: [{ ...scores[0], hail_mary: 3 }] }), 'Ann won the hole and the skins with a ×3 Hail Mary.')
  assert.equal(holeOutcome({ ...hole, winner_id: 'gone', scores }), 'A former member won the hole and the skins.')
  assert.equal(holeOutcome({ ...tiebreak, winner_id: 'a', scores }), 'Ann won the tiebreaker.')
  assert.equal(seriesResult({ number: 1, winner: 'Ann', win_reason: 'hole_in_one' }), 'Ann won series 1 with a hole in one.')
})
