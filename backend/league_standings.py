"""League standings derived from saved hole results. Pure: no database, HTTP or clock.

Everything the league hasn't decided stays visibly provisional:
  * Speedle and MFC points need a winner criterion, so they are reported as None (undecided), never 0.
  * A hole whose Skins can't be decided by the rules is PENDING until the owner adjudicates it, and
    every later jackpot is unknown until then.
  * The round winner is not decided here; `leaders` is only the current lowest total.
"""

import league_scoring as scoring

SOLVED = "solved"


def resolve_outcome(entries):
    """Skins outcome from the rules alone. Equal-attempt finishes need a league decision, so they stay PENDING."""
    solved = [(player, entry["attempts"]) for player, entry in entries.items() if entry["status"] == SOLVED]
    if not solved:
        return scoring.TIE
    best = min(attempts for _, attempts in solved)
    leaders = sorted(player for player, attempts in solved if attempts == best)
    return scoring.winner(leaders[0]) if len(leaders) == 1 else scoring.PENDING


def tied_leaders(entries):
    """The players an owner may name as Skins winner of a hole that finished level on attempts."""
    solved = {player: entry["attempts"] for player, entry in entries.items() if entry["status"] == SOLVED}
    if not solved:
        return []
    best = min(solved.values())
    return sorted(player for player, attempts in solved.items() if attempts == best)


def hole_outcome(hole):
    if hole["status"] != "closed" or hole["outcome_kind"] is None:
        return scoring.PENDING
    if hole["outcome_kind"] == "WINNER":
        return scoring.winner(hole["outcome_player_id"])
    return scoring.TIE if hole["outcome_kind"] == "TIE" else scoring.PENDING


def build_standings(holes, members):
    """holes: dicts ordered by number with entries {player: {status, attempts, points}}. members: {id, name} dicts."""
    holes = sorted(holes, key=lambda hole: hole["number"])
    schedule = scoring.skins_schedule([hole_outcome(hole) for hole in holes])

    totals = {member["id"]: {"golf": 0, "skins": 0, "holes": 0} for member in members}
    rows = []
    provisional = False
    for hole, skins in zip(holes, schedule):
        closed = hole["status"] == "closed"
        decided = closed and skins.final
        hole_provisional = not decided
        provisional = provisional or hole_provisional

        players = {}
        for player, entry in hole["entries"].items():
            if player not in totals:
                # Left the league: their past results still show, but they have no standing.
                continue
            golf = entry["points"] if closed else None
            award = skins.value if decided and skins.winner_id == player else 0
            players[player] = {
                "attempts": entry["attempts"],
                "status": entry["status"],
                "golf": golf,
                "skins": award if decided else None,
                "speedle": None,
                "mfc": None,
            }
            if closed and golf is not None:
                totals[player]["golf"] += golf
                totals[player]["holes"] += 1
            if decided:
                totals[player]["skins"] += award

        rows.append(
            {
                "number": hole["number"],
                "status": hole["status"],
                "provisional": hole_provisional,
                "skins_value": skins.value,
                "skins_winner_id": skins.winner_id if decided else None,
                "needs_decision": closed and hole["outcome_kind"] == "PENDING",
                "speedle_eligible": scoring.speedle_eligible(hole["number"]),
                "mfc_eligible": scoring.mfc_eligible(hole["number"], hole["weekend_or_holiday"]),
                "hmo_eligible": scoring.hmo_eligible(hole["number"]),
                "players": players,
            }
        )

    standings = [
        {
            "player_id": member["id"],
            "display_name": member["name"],
            "holes": totals[member["id"]]["holes"],
            "golf": totals[member["id"]]["golf"],
            "skins": totals[member["id"]]["skins"],
            "total": scoring.hole_total(golf=totals[member["id"]]["golf"], skins=totals[member["id"]]["skins"]),
        }
        for member in members
    ]
    standings.sort(key=lambda row: (row["total"], row["display_name"].lower(), row["player_id"]))
    played = [row for row in standings if row["holes"] > 0]
    leaders = scoring.round_leaders({row["player_id"]: row["total"] for row in played})
    return {
        "holes": rows,
        "standings": standings,
        "leaders": leaders,
        # Speedle and MFC are never counted until the league decides how they're won.
        "provisional": provisional,
        "undecided_components": ["speedle", "mfc"],
        "next_skins_value": scoring.next_skins_value([hole_outcome(hole) for hole in holes]),
    }
