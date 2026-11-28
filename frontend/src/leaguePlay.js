import { formatPoints } from './play.js'

const ruleLabels = {
  PICK_COMMON: 'Common word',
  LAST_WORD_FIRST: 'Last word first',
  PICK_OWN: 'Pick your own',
}

export function ruleLabel(rule) {
  return ruleLabels[rule] ?? rule
}

// What a player should see about the starting word for the current hole.
export function startingWordHint(hole, selectorIsYou) {
  if (hole.starting_word_rule === 'PICK_COMMON') {
    if (hole.common_word) return `Everyone starts with ${hole.common_word.toUpperCase()}.`
    return selectorIsYou
      ? 'You pick the starting word for everyone.'
      : `Waiting for ${hole.selector.display_name} to pick the starting word.`
  }
  if (hole.starting_word_rule === 'LAST_WORD_FIRST') return hole.rule_note ?? 'Last word first.'
  return 'Pick your own starting word.'
}

export function playerStateLabel(player) {
  if (player.status) {
    if (player.status === 'solved') return `Solved in ${player.attempts}`
    return player.status === 'dnf' ? 'Did not finish' : 'Not solved'
  }
  return { not_started: 'Not started', playing: 'Playing', finished: 'Finished' }[player.state] ?? player.state
}

// Speedle and MFC are undecided league rules, so they show as pending rather than as zero.
export function componentText(value) {
  return value === null || value === undefined ? 'Pending' : formatPoints(value)
}

export function skinsJackpotText(value) {
  return value === null || value === undefined ? 'Pending a decision' : formatPoints(value)
}

export function leaderNames(standings) {
  const byId = new Map(standings.standings.map((row) => [row.player_id, row.display_name]))
  return standings.leaders.map((id) => byId.get(id)).filter(Boolean)
}
