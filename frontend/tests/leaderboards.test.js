import assert from 'node:assert/strict'
import test from 'node:test'
import { boardPath, formatAverage, OVERALL, sortBoard } from '../src/leaderboards.js'

const players = [
  { player_id: 'c', display_name: 'Cy', holes: 0, solved: 0, points: null, average: null, fastest_solve_ms: null },
  { player_id: 'a', display_name: 'Al', holes: 3, solved: 3, points: -4, average: -1.33, fastest_solve_ms: 9000 },
  { player_id: 'b', display_name: 'Bo', holes: 8, solved: 6, points: 2, average: 0.25, fastest_solve_ms: 4000 },
  { player_id: 'd', display_name: 'Di', holes: 3, solved: 2, points: -4, average: -1.33, fastest_solve_ms: null },
]

const names = (rows) => rows.map((row) => row.display_name)

test('points and times sort lowest first, counts highest first, missing values last', () => {
  assert.deepEqual(names(sortBoard(players, 'points')), ['Al', 'Di', 'Bo', 'Cy'])
  assert.deepEqual(names(sortBoard(players, 'fastest_solve_ms')), ['Bo', 'Al', 'Cy', 'Di'])
  assert.deepEqual(names(sortBoard(players, 'holes')), ['Bo', 'Al', 'Di', 'Cy'])
  assert.deepEqual(names(sortBoard(players, 'nonsense')), names(sortBoard(players, 'points')))
})

test('sorting leaves the original list alone', () => {
  const before = names(players)
  sortBoard(players, 'holes')
  assert.deepEqual(names(players), before)
})

test('board paths and averages', () => {
  assert.equal(boardPath(OVERALL), '/leaderboards/overall')
  assert.equal(boardPath('abc'), '/leaderboards/leagues/abc')
  assert.equal(formatAverage(-1.333), '-1.33')
  assert.equal(formatAverage(0.5), '+0.50')
  assert.equal(formatAverage(null), '–')
})
