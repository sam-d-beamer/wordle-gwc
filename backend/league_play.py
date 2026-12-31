"""Competition inside a league: one hole a day, grouped into rounds and series, played by rulesets/RULESET_2.md.

Nothing runs on a timer. Every request first calls sync(), which closes a hole whose day is over (or that
everyone has finished), moves the round and series on, and opens today's hole. league_scoring.py makes all
the scoring decisions; this module loads, stores and shows them.

Each player's play of a hole is an ordinary game in dbo.games (mode 'league') with its guesses in
dbo.game_guesses. dbo.league_hole_entries links the hole and player to that game and stores each part of
the player's score.
"""

from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import UUID

import mssql_python
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

import daily
import holiday_calendars
import league_scoring as scoring
from auth import database_unavailable, no_store, require_player, require_same_origin
from database import DatabaseConfigurationError, get_connection
from games import FEEDBACK_NAMES, GuessRequest, apply_guess, load_guesses
from leagues import error, membership
from wordle import MAX_GUESSES, choose_answer, is_valid_guess

league_play_router = APIRouter(prefix="/leagues/{league_id}")

RECENT_ANSWERS_TO_AVOID = 150


class LeagueGuess(GuessRequest):
    # Starting with the wrong word costs the hole, so the player has to say they mean it.
    accept_wrong_start: bool = False


class WordBody(BaseModel):
    word: str = Field(min_length=1, max_length=32)


def now():
    return datetime.now(timezone.utc)


# --- Loading ------------------------------------------------------------------------------------------


def rows(cursor, sql, *params):
    cursor.execute(sql, params)
    names = [column[0] for column in cursor.description]
    return [
        {name: str(value) if isinstance(value, UUID) else value for name, value in zip(names, row)}
        for row in cursor.fetchall()
    ]


def one(cursor, sql, *params):
    found = rows(cursor, sql, *params)
    return found[0] if found else None


def load_members(cursor, league_id):
    return rows(
        cursor,
        """
        SELECT p.id, p.display_name AS name, m.joined_at
        FROM dbo.league_members AS m JOIN dbo.players AS p ON p.id = m.player_id
        WHERE m.league_id = ? ORDER BY m.joined_at, p.id
        """,
        league_id,
    )


def active_series(cursor, league_id):
    return one(cursor, "SELECT * FROM dbo.league_series WHERE league_id = ? AND completed_at IS NULL", league_id)


def active_round(cursor, series_id):
    return one(cursor, "SELECT * FROM dbo.league_rounds WHERE series_id = ? AND completed_at IS NULL", series_id)


def open_hole_of(cursor, league_id):
    return one(cursor, "SELECT * FROM dbo.league_holes WHERE league_id = ? AND status = 'open'", league_id)


def load_entries(cursor, hole_id):
    found = rows(
        cursor,
        """
        SELECT e.*, g.status, g.attempts, g.duration_ms
        FROM dbo.league_hole_entries AS e JOIN dbo.games AS g ON g.id = e.game_id WHERE e.hole_id = ?
        """,
        hole_id,
    )
    return {entry["player_id"]: entry for entry in found}


def tiebreak_players(cursor, round_id):
    return {row["player_id"] for row in rows(cursor, "SELECT player_id FROM dbo.league_tiebreakers WHERE round_id = ?", round_id)}


def saw_word_elsewhere(cursor, league, day):
    """Members who already met the day's word in Daily or another league, so can't fairly play it here."""
    if league["word_source"] != "daily":
        return set()
    return {
        row["player_id"]
        for row in rows(
            cursor,
            """
            SELECT m.player_id FROM dbo.league_members AS m
            WHERE m.league_id = ? AND (
                EXISTS (SELECT 1 FROM dbo.daily_games AS d WHERE d.player_id = m.player_id AND d.puzzle_date = ?)
                OR EXISTS (
                    SELECT 1 FROM dbo.league_hole_entries AS e
                    JOIN dbo.league_holes AS h ON h.id = e.hole_id
                    JOIN dbo.leagues AS l ON l.id = h.league_id
                    WHERE e.player_id = m.player_id AND h.play_date = ? AND l.word_source = 'daily' AND l.id <> m.league_id
                )
            )
            """,
            league["id"], day, day,
        )
    }


def allowed_players(cursor, league, round_, members, day):
    """Members who may play the day's hole. Only the tied players play a tiebreaker."""
    tied = tiebreak_players(cursor, round_["id"])
    seen = saw_word_elsewhere(cursor, league, day)
    return [m for m in members if m["id"] not in seen and (not tied or m["id"] in tied)]


def expected_players(allowed, entries, hole):
    """Players the hole waits for. Someone who joined after it opened may play it but isn't held to it."""
    return [m["id"] for m in allowed if m["id"] in entries or m["joined_at"] <= hole["opened_at"]]


# --- Moving the league on -----------------------------------------------------------------------------


def create_entry(cursor, hole_id, player_id, *, wrong_start=False, dnf=False):
    status, points, completed = ("'dnf'", "3", "SYSUTCDATETIME()") if dnf else ("'in_progress'", "NULL", "NULL")
    cursor.execute(
        f"""
        INSERT INTO dbo.games (player_id, answer, mode, status, points, completed_at)
        OUTPUT inserted.id
        SELECT ?, answer, 'league', {status}, {points}, {completed} FROM dbo.league_holes WHERE id = ?
        """,
        (player_id, hole_id),
    )
    game_id = str(cursor.fetchone()[0])
    cursor.execute(
        "INSERT INTO dbo.league_hole_entries (hole_id, player_id, game_id, wrong_start) VALUES (?, ?, ?, ?)",
        (hole_id, player_id, game_id, wrong_start),
    )
    return game_id


def load_plays(cursor, hole_id, expected):
    guesses = defaultdict(list)
    for row in rows(
        cursor,
        """
        SELECT e.player_id, g.word, g.feedback
        FROM dbo.league_hole_entries AS e JOIN dbo.game_guesses AS g ON g.game_id = e.game_id
        WHERE e.hole_id = ? ORDER BY e.player_id, g.guess_number
        """,
        hole_id,
    ):
        guesses[row["player_id"]].append((row["word"], row["feedback"]))
    entries = load_entries(cursor, hole_id)
    return {
        player: scoring.Play(
            status=entries[player]["status"],
            attempts=entries[player]["attempts"],
            duration_ms=entries[player]["duration_ms"],
            guesses=tuple(guesses[player]),
            wrong_start=bool(entries[player]["wrong_start"]),
        )
        for player in expected
    }


def round_totals(cursor, round_id, players):
    totals = dict.fromkeys(players, None)
    for row in rows(
        cursor,
        """
        SELECT e.player_id, SUM(e.golf_points + e.skins_points + e.speedle_points + e.mfc_points) AS total
        FROM dbo.league_hole_entries AS e JOIN dbo.league_holes AS h ON h.id = e.hole_id
        WHERE h.round_id = ? AND e.golf_points IS NOT NULL GROUP BY e.player_id
        """,
        round_id,
    ):
        if row["player_id"] in totals:
            totals[row["player_id"]] = row["total"]
    return {player: total for player, total in totals.items() if total is not None}


def round_wins(cursor, series_id):
    return {
        row["player_id"]: row["wins"]
        for row in rows(
            cursor,
            """
            SELECT winner_player_id AS player_id, COUNT(*) AS wins FROM dbo.league_rounds
            WHERE series_id = ? AND winner_player_id IS NOT NULL GROUP BY winner_player_id
            """,
            series_id,
        )
    }


def finish_round(cursor, round_id, player_id):
    cursor.execute(
        "UPDATE dbo.league_rounds SET completed_at = SYSUTCDATETIME(), winner_player_id = ? WHERE id = ?",
        (player_id, round_id),
    )


def finish_series(cursor, round_, player_id, reason):
    finish_round(cursor, round_["id"], player_id)
    cursor.execute(
        "UPDATE dbo.league_series SET completed_at = SYSUTCDATETIME(), winner_player_id = ?, win_reason = ? WHERE id = ?",
        (player_id, reason, round_["series_id"]),
    )


def start_round(cursor, series_id, number):
    cursor.execute("INSERT INTO dbo.league_rounds (series_id, round_number) VALUES (?, ?)", (series_id, number))


def close_hole(cursor, round_, hole, members, expected):
    """Score the hole, store every part of each score, and move the round and series on."""
    cursor.execute(
        """
        UPDATE g SET status = 'dnf', points = 3, completed_at = SYSUTCDATETIME()
        FROM dbo.games AS g JOIN dbo.league_hole_entries AS e ON e.game_id = g.id
        WHERE e.hole_id = ? AND g.status = 'in_progress'
        """,
        (hole["id"],),
    )
    entries = load_entries(cursor, hole["id"])
    for player in expected:
        if player not in entries:
            create_entry(cursor, hole["id"], player, dnf=True)
    plays = load_plays(cursor, hole["id"], expected)
    tiebreak = hole["kind"] == "tiebreak"

    if tiebreak:
        result, winner = None, scoring.hole_winner(plays)
    else:
        result = scoring.score_hole(hole["hole_number"], plays, skins_value=hole["skins_value"], mfc=hole["mfc_value"])
        winner = result.winner
        for player, score in result.scores.items():
            cursor.execute(
                """
                UPDATE dbo.league_hole_entries
                SET golf_points = ?, skins_points = ?, speedle_points = ?, mfc_points = ?, hail_mary = ?, clues_followed = ?
                WHERE hole_id = ? AND player_id = ?
                """,
                (score.golf, score.skins, score.speedle, score.mfc, score.hail_mary, score.clues_followed, hole["id"], player),
            )
    cursor.execute(
        """
        UPDATE dbo.league_holes
        SET status = 'closed', closed_at = SYSUTCDATETIME(), outcome_kind = ?, outcome_player_id = ?, outcome_source = 'rule'
        WHERE id = ?
        """,
        ("WINNER" if winner else "TIE", winner, hole["id"]),
    )

    if tiebreak:
        if winner:
            finish_series(cursor, round_, winner, "tiebreak")
        return

    totals = round_totals(cursor, round_["id"], [m["id"] for m in members])
    outcome = scoring.after_hole(
        hole["hole_number"], result, totals, round_wins(cursor, round_["series_id"]),
        must_win_last=bool(round_["must_win_last"]),
    )
    if outcome.kind == "SERIES_WON":
        finish_series(cursor, round_, outcome.player, "hole_in_one" if result.aces else "rounds")
    elif outcome.kind == "ROUND_WON":
        finish_round(cursor, round_["id"], outcome.player)
        start_round(cursor, round_["series_id"], round_["round_number"] + 1)
    else:
        for player in outcome.players:
            cursor.execute("INSERT INTO dbo.league_tiebreakers (round_id, player_id) VALUES (?, ?)", (round_["id"], player))
        cursor.execute(
            "UPDATE dbo.league_rounds SET skins_value = ?, mfc_carry = ?, must_win_last = ? WHERE id = ?",
            (result.next_skins, result.next_mfc_carry, outcome.must_win_last, round_["id"]),
        )


def open_hole(cursor, league, round_, members, day, daily_answer):
    last = one(
        cursor, "SELECT TOP (1) hole_number, answer FROM dbo.league_holes WHERE round_id = ? ORDER BY hole_number DESC", round_["id"]
    )
    number = last["hole_number"] + 1 if last else 1
    tiebreak = bool(tiebreak_players(cursor, round_["id"]))
    answer = daily_answer
    if league["word_source"] == "random":
        recent = rows(cursor, "SELECT TOP (?) answer FROM dbo.league_holes WHERE league_id = ? ORDER BY opened_at DESC",
                      RECENT_ANSWERS_TO_AVOID, league["id"])
        answer = choose_answer(row["answer"] for row in recent)
    follows_last = not tiebreak and scoring.starting_word_rule(number) == scoring.StartingWordRule.LAST_WORD_FIRST
    special = holiday_calendars.is_weekend_or_public_holiday(day, league["holiday_calendar"])
    selector = scoring.phase_selector(number, [m["id"] for m in members])
    cursor.execute(
        """
        INSERT INTO dbo.league_holes
            (league_id, round_id, hole_number, kind, answer, common_word, selector_player_id, play_date,
             ruleset_version, opened_by, skins_value, mfc_value)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (league["id"], round_["id"], number, "tiebreak" if tiebreak else "normal", answer,
         last["answer"] if follows_last else None, selector, day, scoring.RULESET_VERSION, selector,
         None if tiebreak else round_["skins_value"],
         None if tiebreak else scoring.mfc_value(number, special, round_["mfc_carry"])),
    )


def waiting_for_word(hole):
    return (hole["kind"] == "normal" and hole["common_word"] is None
            and scoring.starting_word_rule(hole["hole_number"]) == scoring.StartingWordRule.PICK_COMMON)


def sync(cursor, league_id):
    """Bring the league up to date and return it. The league row stays locked, so requests take turns."""
    league_id = str(league_id)
    league = one(cursor, "SELECT * FROM dbo.leagues WHERE id = ?", league_id)
    day = scoring.league_play_date(now(), league["timezone"])

    # Fetching the word can be slow, so it happens before the lock is taken.
    daily_answer = None
    series = active_series(cursor, league_id)
    if league["word_source"] == "daily" and series and series["starts_on"] <= day:
        try:
            daily_answer = daily.ensure_puzzle(cursor, day)
        except HTTPException:
            pass  # Yesterday's hole can still close; today's opens once the word is available.

    cursor.execute("SELECT id FROM dbo.leagues WITH (UPDLOCK, ROWLOCK) WHERE id = ?", (league_id,))
    cursor.fetchone()
    league.update(today=day, word_unavailable=False)
    members = load_members(cursor, league_id)

    hole = open_hole_of(cursor, league_id)
    if hole:
        round_ = one(cursor, "SELECT * FROM dbo.league_rounds WHERE id = ?", hole["round_id"])
        entries = load_entries(cursor, hole["id"])
        allowed = allowed_players(cursor, league, round_, members, hole["play_date"])
        expected = expected_players(allowed, entries, hole)
        done = expected and all(p in entries and entries[p]["status"] != "in_progress" for p in expected)
        if done or hole["play_date"] < day:
            close_hole(cursor, round_, hole, members, expected)
        elif waiting_for_word(hole) and hole["selector_player_id"] not in {m["id"] for m in members}:
            # The selector left before choosing, so the job passes to whoever now holds their place.
            selector = scoring.phase_selector(hole["hole_number"], [m["id"] for m in members])
            cursor.execute("UPDATE dbo.league_holes SET selector_player_id = ? WHERE id = ?", (selector, hole["id"]))

    series = active_series(cursor, league_id)
    if series is None or day < series["starts_on"] or open_hole_of(cursor, league_id):
        return league
    if one(cursor, "SELECT 1 AS played FROM dbo.league_holes WHERE league_id = ? AND play_date = ? AND round_id IS NOT NULL",
           league_id, day):
        return league
    round_ = active_round(cursor, series["id"])
    if not tiebreak_players(cursor, round_["id"]) & {m["id"] for m in members}:
        # Everyone in a tiebreaker has left, so ordinary play resumes.
        cursor.execute("DELETE FROM dbo.league_tiebreakers WHERE round_id = ?", (round_["id"],))
    if league["word_source"] == "daily" and daily_answer is None:
        league["word_unavailable"] = True
    elif allowed_players(cursor, league, round_, members, day):
        open_hole(cursor, league, round_, members, day, daily_answer)
    return league


# --- Showing the league -------------------------------------------------------------------------------


def score_view(entry):
    """Each part of a player's score for a closed hole. Tiebreakers have a result but no points."""
    parts = {part: entry[f"{part}_points"] for part in ("golf", "skins", "speedle", "mfc")}
    return {
        "status": entry["status"],
        "attempts": entry["attempts"],
        "duration_ms": entry["duration_ms"],
        "wrong_start": bool(entry["wrong_start"]),
        "clues_followed": None if entry["clues_followed"] is None else bool(entry["clues_followed"]),
        "hail_mary": entry["hail_mary"],
        **parts,
        "total": None if parts["golf"] is None else sum(parts.values()),
    }


def hole_view(hole, entries, names):
    number, normal, closed = hole["hole_number"], hole["kind"] == "normal", hole["status"] == "closed"
    rule = scoring.starting_word_rule(number) if normal else scoring.StartingWordRule.PICK_OWN
    return {
        "id": hole["id"],
        "round_number": hole["round_number"],
        "number": number,
        "kind": hole["kind"],
        "status": hole["status"],
        "play_date": hole["play_date"].isoformat(),
        "phase": scoring.phase_number(number),
        "final_phase": normal and number >= scoring.PHINAL_PHASE_FIRST_HOLE,
        "starting_word_rule": rule.value,
        "start_word": hole["common_word"],
        "waiting_for_start_word": not closed and waiting_for_word(hole),
        "selector": {"id": hole["selector_player_id"], "display_name": names.get(hole["selector_player_id"], "A former member")},
        "skins_value": hole["skins_value"],
        "speedle": normal and scoring.speedle_eligible(number),
        "mfc_value": hole["mfc_value"] or 0,
        "hail_mary": normal and scoring.hail_mary_eligible(number),
        "max_guesses": MAX_GUESSES,
        # Results and the word stay hidden until the hole closes, so nobody can use them while still playing.
        "answer": hole["answer"] if closed else None,
        "winner_id": hole["outcome_player_id"],
        "scores": [
            {"player_id": player, "display_name": names[player], **score_view(entry)}
            for player, entry in sorted(entries.items(), key=lambda item: (item[1]["status"] != "solved" or item[1]["wrong_start"], item[1]["attempts"]))
            if player in names
        ] if closed else [],
    }


def player_states(entries, allowed, members, player_id):
    allowed_ids = {m["id"] for m in allowed}

    def state(member):
        entry = entries.get(member["id"])
        if entry is None:
            return "not_started" if member["id"] in allowed_ids else "sitting_out"
        return "playing" if entry["status"] == "in_progress" else "finished"

    return [{"id": m["id"], "display_name": m["name"], "state": state(m), "is_you": m["id"] == player_id} for m in members]


def standings(cursor, series_id, round_id, members, player_id):
    """One total per player for the round and the series, plus running Speedle and May Follow Clues points."""
    totals = {
        row["player_id"]: row
        for row in rows(
            cursor,
            """
            SELECT e.player_id, COUNT(*) AS holes,
                   SUM(e.golf_points + e.skins_points + e.speedle_points + e.mfc_points) AS series_total,
                   SUM(CASE WHEN h.round_id = ? THEN e.golf_points + e.skins_points + e.speedle_points + e.mfc_points ELSE 0 END)
                       AS round_total,
                   SUM(e.speedle_points) AS speedle_total,
                   SUM(e.mfc_points) AS mfc_total
            FROM dbo.league_hole_entries AS e
            JOIN dbo.league_holes AS h ON h.id = e.hole_id
            JOIN dbo.league_rounds AS r ON r.id = h.round_id
            WHERE r.series_id = ? AND e.golf_points IS NOT NULL
            GROUP BY e.player_id
            """,
            round_id, series_id,
        )
    }
    wins = round_wins(cursor, series_id)
    fields = ("holes", "round_total", "series_total", "speedle_total", "mfc_total")
    table = [
        {"player_id": m["id"], "display_name": m["name"], "is_you": m["id"] == player_id, "rounds_won": wins.get(m["id"], 0),
         **{name: totals.get(m["id"], {}).get(name, 0) for name in fields}}
        for m in members
    ]
    return sorted(table, key=lambda row: (row["holes"] == 0, row["round_total"], row["display_name"].lower(), row["player_id"]))


def play_view(cursor, league, player_id, role):
    """Everything the league screen needs: the series, today's or the latest hole, past holes and standings."""
    player_id = str(player_id)
    members = load_members(cursor, league["id"])
    names = {m["id"]: m["name"] for m in members}
    view = {
        "today": league["today"].isoformat(),
        "word_source": league["word_source"],
        "word_unavailable": league["word_unavailable"],
        "series": None, "round": None, "hole": None, "history": [], "standings": [], "rounds": [],
        "can_start": role == "owner",
    }
    series = one(cursor, "SELECT TOP (1) * FROM dbo.league_series WHERE league_id = ? ORDER BY series_number DESC", league["id"])
    if series is None:
        return view

    past_rounds = rows(cursor, "SELECT * FROM dbo.league_rounds WHERE series_id = ? ORDER BY round_number", series["id"])
    round_ = past_rounds[-1]
    winner_name = lambda player: names.get(player, "A former member") if player else None
    view["can_start"] = role == "owner" and series["completed_at"] is not None
    view["series"] = {
        "number": series["series_number"],
        "starts_on": series["starts_on"].isoformat(),
        "completed": series["completed_at"] is not None,
        "winner": winner_name(series["winner_player_id"]),
        "win_reason": series["win_reason"],
    }
    view["round"] = {
        "number": round_["round_number"],
        "next_skins_value": round_["skins_value"],
        "must_win_last": bool(round_["must_win_last"]),
    }
    view["rounds"] = [{"number": r["round_number"], "winner": winner_name(r["winner_player_id"])}
                      for r in past_rounds if r["completed_at"] is not None]
    view["standings"] = standings(cursor, series["id"], round_["id"], members, player_id)

    holes = rows(
        cursor,
        """
        SELECT h.*, r.round_number FROM dbo.league_holes AS h JOIN dbo.league_rounds AS r ON r.id = h.round_id
        WHERE r.series_id = ? ORDER BY r.round_number DESC, h.hole_number DESC
        """,
        series["id"],
    )
    entries = defaultdict(dict)
    for entry in rows(
        cursor,
        """
        SELECT e.*, g.status, g.attempts, g.duration_ms
        FROM dbo.league_hole_entries AS e
        JOIN dbo.games AS g ON g.id = e.game_id
        JOIN dbo.league_holes AS h ON h.id = e.hole_id
        JOIN dbo.league_rounds AS r ON r.id = h.round_id
        WHERE r.series_id = ?
        """,
        series["id"],
    ):
        entries[entry["hole_id"]][entry["player_id"]] = entry

    current = next((hole for hole in holes if hole["status"] == "open" or hole["play_date"] == league["today"]), None)
    if current:
        hole_entries = entries[current["id"]]
        mine = hole_entries.get(player_id)
        hole = hole_view(current, hole_entries, names)
        allowed = allowed_players(cursor, league, {"id": current["round_id"]}, members, current["play_date"])
        hole["players"] = player_states(hole_entries, allowed, members, player_id)
        hole["you"] = {
            "status": mine["status"] if mine else hole["players"][[m["id"] for m in members].index(player_id)]["state"],
            "attempts": mine["attempts"] if mine else 0,
            "duration_ms": mine["duration_ms"] if mine else None,
            "wrong_start": bool(mine["wrong_start"]) if mine else False,
            "guesses": [{"word": word, "feedback": [FEEDBACK_NAMES[letter] for letter in feedback]}
                        for word, feedback in load_guesses(cursor, mine["game_id"])] if mine else [],
        }
        view["hole"] = hole
    view["history"] = [hole_view(hole, entries[hole["id"]], names) for hole in holes if hole["status"] == "closed"]
    return view


# --- Endpoints ----------------------------------------------------------------------------------------


@contextmanager
def league_request(league_id, request, response):
    """A signed-in member's request against an up-to-date, locked league: (cursor, league, player_id, role)."""
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = str(require_player(cursor, request)[0])
            role = membership(cursor, league_id, player_id)
            if role is None:
                raise error(404, "League not found.")
            yield cursor, sync(cursor, league_id), player_id, role
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None


def require_open_hole(cursor, league, hole_id):
    hole = one(cursor, "SELECT * FROM dbo.league_holes WHERE id = ? AND league_id = ? AND round_id IS NOT NULL",
               str(hole_id), league["id"])
    if hole is None:
        raise error(404, "Hole not found.")
    if hole["status"] != "open":
        raise error(409, "This hole is closed.")
    return hole


@league_play_router.get("/play")
def get_play(league_id: UUID, request: Request, response: Response):
    with league_request(league_id, request, response) as (cursor, league, player_id, role):
        return play_view(cursor, league, player_id, role)


@league_play_router.post("/series", status_code=201)
def start_series(league_id: UUID, request: Request, response: Response):
    """The owner starts a series once everyone has joined. After that a hole opens every day by itself."""
    require_same_origin(request)
    with league_request(league_id, request, response) as (cursor, league, player_id, role):
        if role != "owner":
            raise error(403, "Only the league owner can do that.")
        if active_series(cursor, league["id"]):
            raise error(409, "This league already has a series in play.")
        day = league["today"]
        played = one(cursor, "SELECT 1 AS played FROM dbo.league_holes WHERE league_id = ? AND play_date = ? AND round_id IS NOT NULL",
                     league["id"], day)
        # If anyone already knows today's word, the first hole is tomorrow so that nobody misses it.
        if played or saw_word_elsewhere(cursor, league, day):
            day += timedelta(days=1)
        cursor.execute(
            """
            INSERT INTO dbo.league_series (league_id, series_number, starts_on) OUTPUT inserted.id
            SELECT ?, COALESCE(MAX(series_number), 0) + 1, ? FROM dbo.league_series WHERE league_id = ?
            """,
            (league["id"], day, league["id"]),
        )
        start_round(cursor, str(cursor.fetchone()[0]), 1)
        return play_view(cursor, sync(cursor, league_id), player_id, role)


@league_play_router.post("/holes/{hole_id}/start-word")
def set_start_word(league_id: UUID, hole_id: UUID, body: WordBody, request: Request, response: Response):
    require_same_origin(request)
    word = body.word.strip().lower()
    with league_request(league_id, request, response) as (cursor, league, player_id, role):
        hole = require_open_hole(cursor, league, hole_id)
        if hole["selector_player_id"] != player_id:
            raise error(403, "Only this phase's selector can pick the start word.")
        if not waiting_for_word(hole):
            raise error(409, "This hole isn't waiting for a start word.")
        if not is_valid_guess(word):
            raise error(422, "That word isn't in the word list.")
        cursor.execute("UPDATE dbo.league_holes SET common_word = ? WHERE id = ?", (word, hole["id"]))
        return play_view(cursor, league, player_id, role)


@league_play_router.post("/holes/{hole_id}/guesses")
def submit_guess(league_id: UUID, hole_id: UUID, body: LeagueGuess, request: Request, response: Response):
    require_same_origin(request)
    word = body.word.strip().lower()
    with league_request(league_id, request, response) as (cursor, league, player_id, role):
        hole = require_open_hole(cursor, league, hole_id)
        if waiting_for_word(hole):
            raise error(409, "Waiting for the selector to pick the start word.")
        members = load_members(cursor, league["id"])
        allowed = allowed_players(cursor, league, {"id": hole["round_id"]}, members, hole["play_date"])
        if player_id not in {m["id"] for m in allowed}:
            raise error(409, "You're sitting this hole out.")

        entry = load_entries(cursor, hole["id"]).get(player_id)
        required = hole["common_word"]
        if entry is None:
            if body.guess_number != 1:
                raise error(409, "Your board is out of date.")
            wrong_start = required is not None and word != required
            if wrong_start and is_valid_guess(word) and not body.accept_wrong_start:
                raise error(422, f"This hole starts with {required.upper()}. Any other word scores +3.")
            game = (create_entry(cursor, hole["id"], player_id, wrong_start=wrong_start), "in_progress", 0, None, hole["answer"])
        else:
            game = (entry["game_id"], entry["status"], entry["attempts"], None, hole["answer"])
        # The last solution is a legal start word even if the word list doesn't have it.
        apply_guess(cursor, game, word, body.guess_number, also_valid=required)
        # Closes the hole if that was the last player to finish.
        return play_view(cursor, sync(cursor, league_id), player_id, role)
