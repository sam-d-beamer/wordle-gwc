"""League scoring rules from rulesets/RULESET_1.md as pure, deterministic functions.

Nothing here touches the database, HTTP or the clock. Rules the league has not decided yet
(see the decision register in learning/RULESET_1_AGENT.md) are not guessed: they surface as
PENDING outcomes or as explicit "decision required" results so callers can show provisional scores.
"""

from collections import Counter
from dataclasses import dataclass
from enum import Enum, IntEnum
from zoneinfo import ZoneInfo

GOLF_POINTS_BY_ATTEMPTS = {1: -3, 2: -2, 3: -1, 4: 0, 5: 1, 6: 2}
DID_NOT_FINISH_POINTS = 3
CHEAT_POINTS = 4

BASE_SKINS_VALUE = -2
SPEEDLE_POINTS = -1
MFC_POINTS = -1
PHINAL_PHASE_FIRST_HOLE = 16
FIRST_HMO_HOLE = 18
SCHEDULED_HOLES = 18
SERIES_TARGET_ROUND_WINS = 3


class StartingWordRule(str, Enum):
    PICK_COMMON = "PICK_COMMON"
    LAST_WORD_FIRST = "LAST_WORD_FIRST"  # "last word" is still undefined (decision register)
    PICK_OWN = "PICK_OWN"


class HmoMultiplier(IntEnum):
    HMO_NONE = 1
    HMO_X2 = 2
    HMO_X3 = 3
    HMO_X4 = 4


@dataclass(frozen=True)
class HoleOutcome:
    """Who won a hole's Skins: supplied by a separately validated outcome resolver."""

    kind: str  # WINNER, TIE or PENDING
    player_id: str | None = None


TIE = HoleOutcome("TIE")
PENDING = HoleOutcome("PENDING")


def winner(player_id):
    return HoleOutcome("WINNER", player_id)


def _check_hole(hole_number):
    if not isinstance(hole_number, int) or hole_number < 1:
        raise ValueError("Hole numbers start at 1.")


def golf_points(attempts, *, solved, cheat=False):
    """Cheating overrides the normal score. Its effect on bonuses and Skins is an open league decision."""
    if cheat:
        return CHEAT_POINTS
    if not solved:
        return DID_NOT_FINISH_POINTS
    return GOLF_POINTS_BY_ATTEMPTS[attempts]


def phase_number(hole_number):
    _check_hole(hole_number)
    return (hole_number - 1) // 3 + 1


def phase_slot(hole_number):
    _check_hole(hole_number)
    return (hole_number - 1) % 3 + 1


def starting_word_rule(hole_number):
    return (StartingWordRule.PICK_COMMON, StartingWordRule.LAST_WORD_FIRST, StartingWordRule.PICK_OWN)[
        phase_slot(hole_number) - 1
    ]


def phase_selector(hole_number, players):
    """The player who picks the common word rotates each phase through the league's ordered players."""
    if not players:
        raise ValueError("A league needs players to choose a selector.")
    return players[(phase_number(hole_number) - 1) % len(players)]


@dataclass(frozen=True)
class SkinsHole:
    hole_number: int
    value: int | None  # None while an earlier hole is still PENDING
    winner_id: str | None
    final: bool


def skins_schedule(outcomes):
    """Jackpot and winner for each hole. A tie carries the jackpot (one point larger); a win resets it."""
    holes = []
    value, known = BASE_SKINS_VALUE, True
    for index, outcome in enumerate(outcomes, start=1):
        if outcome.kind not in {"WINNER", "TIE", "PENDING"}:
            raise ValueError(f"Unknown outcome {outcome.kind!r}.")
        holes.append(
            SkinsHole(
                hole_number=index,
                value=value if known else None,
                winner_id=outcome.player_id if outcome.kind == "WINNER" else None,
                final=known and outcome.kind != "PENDING",
            )
        )
        if outcome.kind == "WINNER":
            value = BASE_SKINS_VALUE
        elif outcome.kind == "TIE":
            value -= 1
        else:
            known = False
    return holes


def next_skins_value(outcomes):
    """The jackpot for the next hole, or None while a previous hole is undecided."""
    holes = skins_schedule(outcomes)
    if not holes:
        return BASE_SKINS_VALUE
    last = holes[-1]
    if not last.final:
        return None
    return BASE_SKINS_VALUE if last.winner_id is not None else last.value - 1


def speedle_eligible(hole_number):
    _check_hole(hole_number)
    return hole_number >= PHINAL_PHASE_FIRST_HOLE or hole_number % 2 == 1


def mfc_eligible(hole_number, is_weekend_or_public_holiday):
    """Basic MFC eligibility only. Carryover eligibility is a separate, undecided rule."""
    _check_hole(hole_number)
    return hole_number >= PHINAL_PHASE_FIRST_HOLE or is_weekend_or_public_holiday


def hmo_eligible(hole_number):
    _check_hole(hole_number)
    return hole_number >= FIRST_HMO_HOLE and hole_number % 3 == 0


def classify_repeated_letters(word):
    """Highest qualifying multiplier from letter counts in the declared first word.

    A pair gives x2 (two separate pairs are still x2), a triple x3, and four of a kind or a
    triple plus a separate pair x4.
    """
    counts = sorted(Counter(word.lower()).values(), reverse=True)
    if counts[0] >= 4 or (counts[0] == 3 and len(counts) > 1 and counts[1] >= 2):
        return HmoMultiplier.HMO_X4
    if counts[0] == 3:
        return HmoMultiplier.HMO_X3
    if counts[0] == 2:
        return HmoMultiplier.HMO_X2
    return HmoMultiplier.HMO_NONE


def hmo_multiplier(hole_number, declared_word, *, is_valid_word):
    """HMO needs an eligible hole and a declared, valid starting word; repeats in any other word don't count."""
    if not hmo_eligible(hole_number) or not declared_word or not is_valid_word(declared_word.lower()):
        return HmoMultiplier.HMO_NONE
    return classify_repeated_letters(declared_word)


def hmo_skins_award(skins_value, multiplier):
    """HMO multiplies only the Skins prize for the qualifying player, never golf or bonus points.

    Whether it requires an outright win, and how several HMO players interact, are open decisions.
    """
    return skins_value * int(multiplier)


def hole_total(golf=0, skins=0, speedle=0, mfc=0):
    return golf + skins + speedle + mfc


def round_total(finalized_hole_totals):
    return sum(finalized_hole_totals)


def round_leaders(totals_by_player):
    """Players with the lowest total so far. This is a standing, not a decision on the round winner.

    Round-winner and tie-break policy are undecided, so callers must present this as provisional.
    """
    if not totals_by_player:
        return []
    best = min(totals_by_player.values())
    return sorted(player for player, total in totals_by_player.items() if total == best)


def round_may_close(hole_number, outcome):
    """No round closes before Hole 18; from Hole 18 it can close once the Skins are won.

    Series-decider handling (the winner must also win the closing hole) is an open decision.
    """
    _check_hole(hole_number)
    return hole_number >= SCHEDULED_HOLES and outcome.kind == "WINNER"


def series_winner(round_wins_by_player):
    """The first player with three round wins, or None. A series is not a fixed five rounds."""
    winners = [player for player, wins in round_wins_by_player.items() if wins >= SERIES_TARGET_ROUND_WINS]
    return winners[0] if len(winners) == 1 else None


def league_play_date(moment, timezone_name):
    """The authoritative hole date in the league's own timezone (handles daylight saving)."""
    if moment.tzinfo is None:
        raise ValueError("Pass a timezone-aware moment.")
    return moment.astimezone(ZoneInfo(timezone_name)).date()


def is_weekend_or_public_holiday(play_date, public_holidays=frozenset()):
    return play_date.weekday() >= 5 or play_date in public_holidays
