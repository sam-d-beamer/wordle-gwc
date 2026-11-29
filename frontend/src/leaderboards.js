// Leaderboard columns. Lower is better for points and times (golf scoring), higher for holes and solves.
export const BOARD_COLUMNS = [
  { key: 'points', label: 'Points', title: 'Lifetime points', lowerIsBetter: true },
  { key: 'average', label: 'Avg', title: 'Average points per hole', lowerIsBetter: true },
  { key: 'holes', label: 'Holes', title: 'Holes played', lowerIsBetter: false },
  { key: 'solved', label: 'Solved', title: 'Holes solved', lowerIsBetter: false },
  { key: 'best_points', label: 'Best', title: 'Best hole', lowerIsBetter: true },
  { key: 'fastest_solve_ms', label: 'Fastest', title: 'Fastest solve', lowerIsBetter: true },
]

export const OVERALL = 'overall'

// Sorts best-first for the chosen column. Players without a value (no holes yet) always go last,
// and ties keep a stable order by name.
export function sortBoard(players, key) {
  const column = BOARD_COLUMNS.find((item) => item.key === key) ?? BOARD_COLUMNS[0]
  const direction = column.lowerIsBetter ? 1 : -1
  return [...players].sort((a, b) => {
    const left = a[column.key]
    const right = b[column.key]
    const missing = (left === null || left === undefined) - (right === null || right === undefined)
    if (missing) return missing
    if (left !== right && left !== null && left !== undefined) return (left - right) * direction
    return a.display_name.localeCompare(b.display_name) || a.player_id.localeCompare(b.player_id)
  })
}

export function boardPath(scope) {
  return scope === OVERALL ? '/leaderboards/overall' : `/leaderboards/leagues/${scope}`
}

export function formatAverage(value) {
  if (value === null || value === undefined) return '–'
  return `${value > 0 ? '+' : ''}${value.toFixed(2)}`
}
