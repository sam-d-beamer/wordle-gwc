import { formatPoints } from './play.js'

const ruleLabels = {
  PICK_COMMON: 'Common start word',
  LAST_WORD_FIRST: 'Yesterday’s word first',
  PICK_OWN: 'Pick your own start word',
}

export function holeTitle(hole) {
  if (hole.kind === 'tiebreak') return 'Tiebreaker hole'
  return `Round ${hole.round_number}, hole ${hole.number}`
}

export function holeSubtitle(hole) {
  if (hole.kind === 'tiebreak') return ruleLabels.PICK_OWN
  const phase = hole.final_phase ? 'Phinal Phase Phrenzy' : `Phase ${hole.phase}`
  return `${phase} · ${ruleLabels[hole.starting_word_rule] ?? hole.starting_word_rule}`
}

// What a player should see about the start word for today's hole.
export function startWordHint(hole, selectorIsYou) {
  if (hole.start_word) return `Start with ${hole.start_word.toUpperCase()}. Any other start word scores +3.`
  if (hole.waiting_for_start_word) {
    return selectorIsYou
      ? 'You pick the start word for everyone.'
      : `Waiting for ${hole.selector.display_name} to pick the start word.`
  }
  return 'Pick your own start word.'
}

// What's up for grabs on this hole, one line each.
export function holeStakes(hole) {
  if (hole.kind === 'tiebreak') return ['The fewest guesses wins the series.']
  const stakes = [`Skins: ${formatPoints(hole.skins_value)} for the only player with the fewest guesses.`]
  if (hole.speedle) stakes.push('Speedle: -1 for the fastest solve.')
  if (hole.mfc_value) stakes.push(`May Follow Clues: ${formatPoints(hole.mfc_value)} if every guess follows the clues.`)
  if (hole.hail_mary) stakes.push('Hail Mary: repeated letters in your start word multiply the skins if you win.')
  return stakes
}

const states = { not_started: 'Not started', playing: 'Playing', finished: 'Finished', sitting_out: 'Sitting this one out' }

export function playerStateLabel(player) {
  return states[player.state] ?? player.state
}

export function resultLabel(score) {
  if (score.wrong_start) return 'Wrong start word'
  if (score.status === 'solved') return `Solved in ${score.attempts}`
  return score.status === 'dnf' ? 'Did not finish' : 'Not solved'
}

// Tiebreaker holes have no points.
export function pointsText(value) {
  return value === null || value === undefined ? '–' : formatPoints(value)
}

export function holeOutcome(hole) {
  const winner = hole.scores.find(({ player_id: id }) => id === hole.winner_id)
  if (hole.kind === 'tiebreak') return winner ? `${winner.display_name} won the tiebreaker.` : 'Tied again, so there’s another tiebreaker.'
  if (!hole.winner_id) return 'No clear winner, so the skins carry over.'
  const name = winner?.display_name ?? 'A former member'
  const multiplier = winner?.hail_mary > 1 ? ` with a ×${winner.hail_mary} Hail Mary` : ''
  return `${name} won the hole and the skins${multiplier}.`
}

const winReasons = {
  rounds: 'with three rounds',
  hole_in_one: 'with a hole in one',
  tiebreak: 'in a hole-in-one tiebreaker',
}

export function seriesResult(series) {
  return `${series.winner} won series ${series.number} ${winReasons[series.win_reason] ?? ''}`.trim() + '.'
}
