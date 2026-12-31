"""League rules from rulesets/RULESET_2.md as pure, deterministic functions.

Nothing here touches the database, HTTP or the clock. league_play.py feeds in saved results, stores what
comes back, and so decides nothing about scoring itself. Lower points are better.
"""

from collections import Counter
from dataclasses import dataclass, field
from enum import Enum
from zoneinfo import ZoneInfo

from wordle import hole_points

RULESET_VERSION = 2

DID_NOT_FINISH_POINTS = 3
BASE_SKINS_VALUE = -2
SPEEDLE_POINTS = -1
MFC_POINTS = -1
HOLES_PER_PHASE = 3
PHINAL_PHASE_FIRST_HOLE = 16
SCHEDULED_HOLES = 18
SERIES_TARGET_ROUND_WINS = 3


class StartingWordRule(str, Enum):
    PICK_COMMON = "PICK_COMMON"
    LAST_WORD_FIRST = "LAST_WORD_FIRST"  # the solution to the previous hole
    PICK_OWN = "PICK_OWN"


def _check_hole(hole_number):
    if not isinstance(hole_number, int) or hole_number < 1:
        raise ValueError("Hole numbers start at 1.")


# --- Phases and start words ---------------------------------------------------------------------------


def phase_number(hole_number):
    _check_hole(hole_number)
    return (hole_number - 1) // HOLES_PER_PHASE + 1


def phase_slot(hole_number):
    _check_hole(hole_number)
    return (hole_number - 1) % HOLES_PER_PHASE + 1


def starting_word_rule(hole_number):
    return (StartingWordRule.PICK_COMMON, StartingWordRule.LAST_WORD_FIRST, StartingWordRule.PICK_OWN)[
        phase_slot(hole_number) - 1
    ]


def phase_selector(hole_number, players):
    """The player who picks the start word rotates each phase through the league's ordered players."""
    if not players:
        raise ValueError("A league needs players to choose a selector.")
    return players[(phase_number(hole_number) - 1) % len(players)]


# --- Which bonuses a hole has -------------------------------------------------------------------------


def speedle_eligible(hole_number):
    _check_hole(hole_number)
    return hole_number >= PHINAL_PHASE_FIRST_HOLE or hole_number % 2 == 1


def mfc_eligible(hole_number, is_weekend_or_public_holiday):
    _check_hole(hole_number)
    return hole_number >= PHINAL_PHASE_FIRST_HOLE or is_weekend_or_public_holiday


def mfc_value(hole_number, is_weekend_or_public_holiday, carried):
    """What following clues is worth on this hole; 0 means no bonus. A carried bonus applies on any day."""
    if carried:
        return carried
    return MFC_POINTS if mfc_eligible(hole_number, is_weekend_or_public_holiday) else 0


def hail_mary_eligible(hole_number):
    _check_hole(hole_number)
    return hole_number >= SCHEDULED_HOLES and hole_number % HOLES_PER_PHASE == 0


def hail_mary_multiplier(word):
    """How many times over the skins are won, from the repeated letters in the start word."""
    first, second = (sorted(Counter(word.lower()).values(), reverse=True) + [0])[:2]
    if first >= 4 or (first == 3 and second == 2):
        return 4
    if first == 3 or (first == 2 and second == 2):
        return 3
    return 2 if first == 2 else 1


# --- Following clues ----------------------------------------------------------------------------------


def follows_clues(earlier, word):
    """Whether a guess uses everything the earlier ones showed.

    earlier: (word, feedback) pairs, with feedback letters c (green), p (yellow) and a (grey).
    """
    used = Counter(word)
    for guess, feedback in earlier:
        for index, letter in enumerate(guess):
            if feedback[index] == "c" and word[index] != letter:
                return False
            if feedback[index] == "p" and word[index] == letter:
                return False
        for letter in set(guess):
            marks = [mark for guessed, mark in zip(guess, feedback) if guessed == letter]
            credited = len(marks) - marks.count("a")
            # A grey copy means the word has no more of that letter than the green and yellow ones.
            if used[letter] < credited or ("a" in marks and used[letter] > credited):
                return False
    return True


def followed_clues(guesses):
    """guesses: every (word, feedback) in order. Each one must fit the clues from all those before it."""
    return all(follows_clues(guesses[:index], word) for index, (word, _) in enumerate(guesses))


# --- Scoring one hole ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Play:
    """One player's finished hole."""

    status: str  # solved, unsolved (used every guess) or dnf (ran out of time)
    attempts: int
    duration_ms: int | None = None
    guesses: tuple = ()  # (word, feedback) in order
    wrong_start: bool = False

    @property
    def counts_as_solved(self):
        # The wrong required start word counts as not finished, whatever happened afterwards.
        return self.status == "solved" and not self.wrong_start

    @property
    def clues_followed(self):
        return self.status != "dnf" and not self.wrong_start and followed_clues(self.guesses)


@dataclass(frozen=True)
class Score:
    golf: int
    skins: int = 0
    speedle: int = 0
    mfc: int = 0
    hail_mary: int = 1
    clues_followed: bool = False

    @property
    def total(self):
        return self.golf + self.skins + self.speedle + self.mfc


@dataclass(frozen=True)
class HoleResult:
    scores: dict
    winner: str | None  # the only player with the fewest guesses
    aces: tuple  # players who got a hole in one
    next_skins: int
    next_mfc_carry: int


def hole_winner(plays):
    solved = {player: play.attempts for player, play in plays.items() if play.counts_as_solved}
    best = min(solved.values(), default=None)
    leaders = [player for player, attempts in solved.items() if attempts == best]
    return leaders[0] if len(leaders) == 1 else None


def speedle_winners(plays):
    """Everyone sharing the fastest eligible solve. Guesses taken don't matter."""
    times = {player: play.duration_ms for player, play in plays.items()
             if play.counts_as_solved and play.duration_ms is not None}
    best = min(times.values(), default=None)
    return {player for player, time in times.items() if time == best}


def golf_points(play):
    return hole_points(True, play.attempts) if play.counts_as_solved else DID_NOT_FINISH_POINTS


def score_hole(hole_number, plays, *, skins_value, mfc):
    """Score a finished hole. mfc is the bonus on offer from mfc_value(), or 0 when there is none."""
    winner = hole_winner(plays)
    fastest = speedle_winners(plays) if speedle_eligible(hole_number) else set()
    golf = {player: golf_points(play) for player, play in plays.items()}
    followed = {player: play.clues_followed for player, play in plays.items()}

    # Level with each other and all following clues: nobody gets the bonus and it grows for the next hole.
    # Someone playing alone can't tie, so their bonus is simply paid.
    carries = mfc != 0 and len(plays) > 1 and len(set(golf.values())) == 1 and all(followed.values())

    scores = {}
    for player, play in plays.items():
        multiplier = 1
        if hail_mary_eligible(hole_number) and play.guesses:
            multiplier = hail_mary_multiplier(play.guesses[0][0])
        scores[player] = Score(
            golf=golf[player],
            skins=skins_value * multiplier if player == winner else 0,
            speedle=SPEEDLE_POINTS if player in fastest else 0,
            mfc=mfc if followed[player] and not carries else 0,
            hail_mary=multiplier,
            clues_followed=followed[player],
        )
    return HoleResult(
        scores=scores,
        winner=winner,
        aces=tuple(player for player, play in plays.items() if play.counts_as_solved and play.attempts == 1),
        next_skins=BASE_SKINS_VALUE if winner is not None else skins_value - 1,
        next_mfc_carry=mfc - 1 if carries else 0,
    )


# --- Rounds and series --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Next:
    """What happens after a hole."""

    kind: str  # CONTINUE, TIEBREAK, ROUND_WON or SERIES_WON
    player: str | None = None
    players: tuple = field(default=())  # who plays the tiebreaker
    must_win_last: bool = False


def round_leader(totals):
    """The only player with the lowest total, or None when it's shared."""
    best = min(totals.values(), default=None)
    leaders = [player for player, total in totals.items() if total == best]
    return leaders[0] if len(leaders) == 1 else None


def after_hole(hole_number, result, totals, round_wins, *, must_win_last=False):
    """Decide what follows a scored hole.

    totals: each player's points this round, including this hole. round_wins: rounds won this series.
    must_win_last: a potential series winner has already failed to win a closing hole this round, so whoever
    finishes it, that player or someone who overtakes them, has to win the hole they finish on.
    """
    if len(result.aces) == 1:
        return Next("SERIES_WON", player=result.aces[0])
    if result.aces:
        return Next("TIEBREAK", players=result.aces)
    leader = round_leader(totals)
    if hole_number < SCHEDULED_HOLES or leader is None:
        return Next("CONTINUE", must_win_last=must_win_last)
    clinches = round_wins.get(leader, 0) + 1 >= SERIES_TARGET_ROUND_WINS
    if (clinches or must_win_last) and result.winner != leader:
        return Next("CONTINUE", must_win_last=True)
    if result.winner is None:
        # A round only ends on a hole somebody wins, so its skins are never left unclaimed.
        return Next("CONTINUE")
    return Next("SERIES_WON" if clinches else "ROUND_WON", player=leader)


# --- Dates --------------------------------------------------------------------------------------------


def league_play_date(moment, timezone_name):
    """The authoritative hole date in the league's own timezone (handles daylight saving)."""
    if moment.tzinfo is None:
        raise ValueError("Pass a timezone-aware moment.")
    return moment.astimezone(ZoneInfo(timezone_name)).date()
