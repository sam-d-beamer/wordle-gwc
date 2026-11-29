"""Competition inside a league: the owner opens a hole, everyone plays the same word, the server scores it.

Each player's play of a hole is an ordinary game in dbo.games (mode 'league') with its guesses in
dbo.game_guesses. dbo.league_hole_entries links the hole and player to that game.
"""

import logging
from datetime import datetime, timezone
from uuid import UUID

import mssql_python
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

import league_scoring as scoring
import league_standings as standings_rules
from auth import database_unavailable, no_store, require_player, require_same_origin
from database import DatabaseConfigurationError, get_connection
from games import ELAPSED_MS, FEEDBACK_NAMES, RECENT_ANSWERS_TO_AVOID
from leagues import error, membership
from wordle import MAX_GUESSES, choose_answer, is_valid_guess, score_guess

logger = logging.getLogger(__name__)

league_play_router = APIRouter(prefix="/leagues/{league_id}")

FINISHED = {"solved", "unsolved", "dnf"}
LAST_WORD_NOTE = "What “last word first” means is still to be decided by the league, so it isn't enforced."


class GuessBody(BaseModel):
    word: str = Field(min_length=1, max_length=32)
    # Lets the server reject a retried request instead of counting a guess twice.
    guess_number: int = Field(ge=1, le=MAX_GUESSES)


class WordBody(BaseModel):
    word: str = Field(min_length=1, max_length=32)


class AdjudicationBody(BaseModel):
    outcome: str = Field(pattern="^(WINNER|TIE)$")
    player_id: UUID | None = None
    note: str | None = Field(default=None, max_length=200)


def require_member(cursor, league_id, player_id, *, owner=False):
    role = membership(cursor, league_id, player_id)
    if role is None:
        raise error(404, "League not found.")
    if owner and role != "owner":
        raise error(403, "Only the league owner can do that.")
    return role


def ordered_members(cursor, league_id):
    cursor.execute(
        """
        SELECT p.id, p.display_name
        FROM dbo.league_members AS m JOIN dbo.players AS p ON p.id = m.player_id
        WHERE m.league_id = ? ORDER BY m.joined_at, p.id
        """,
        (str(league_id),),
    )
    return [{"id": str(row[0]), "name": row[1]} for row in cursor.fetchall()]


def league_settings(cursor, league_id):
    cursor.execute("SELECT timezone, ruleset_version FROM dbo.leagues WHERE id = ?", (str(league_id),))
    return cursor.fetchone()


def find_hole(cursor, league_id, number, *, lock=False):
    hint = " WITH (UPDLOCK, ROWLOCK)" if lock else ""
    cursor.execute(
        f"""
        SELECT id, hole_number, answer, status, selector_player_id, common_word, play_date,
               outcome_kind, outcome_player_id, outcome_source
        FROM dbo.league_holes{hint} WHERE league_id = ? AND hole_number = ?
        """,
        (str(league_id), number),
    )
    return cursor.fetchone()


def load_entries(cursor, hole_id):
    cursor.execute(
        """
        SELECT e.player_id, g.status, g.attempts, g.points, g.id
        FROM dbo.league_hole_entries AS e JOIN dbo.games AS g ON g.id = e.game_id
        WHERE e.hole_id = ?
        """,
        (str(hole_id),),
    )
    return {
        str(row[0]): {"status": row[1], "attempts": row[2], "points": row[3], "game_id": str(row[4])}
        for row in cursor.fetchall()
    }


def load_guesses(cursor, game_id):
    cursor.execute("SELECT word, feedback FROM dbo.game_guesses WHERE game_id = ? ORDER BY guess_number", (str(game_id),))
    return [{"word": row[0], "feedback": [FEEDBACK_NAMES[letter] for letter in row[1]]} for row in cursor.fetchall()]


def create_entry(cursor, hole_id, player_id, *, dnf=False):
    """Start a player's league game for this hole (or record a did-not-finish one) and link it to the hole."""
    status, points, completed = ("'dnf'", "3", "SYSUTCDATETIME()") if dnf else ("'in_progress'", "NULL", "NULL")
    cursor.execute(
        f"""
        INSERT INTO dbo.games (player_id, answer, mode, status, points, completed_at)
        OUTPUT inserted.id
        SELECT ?, answer, 'league', {status}, {points}, {completed} FROM dbo.league_holes WHERE id = ?
        """,
        (str(player_id), str(hole_id)),
    )
    game_id = str(cursor.fetchone()[0])
    cursor.execute(
        "INSERT INTO dbo.league_hole_entries (hole_id, player_id, game_id) VALUES (?, ?, ?)",
        (str(hole_id), str(player_id), game_id),
    )
    return game_id


def finish_unfinished(cursor, hole_id):
    """Closing marks anyone still playing, or who never started, as did-not-finish (+3). The owner decides when."""
    cursor.execute(
        """
        UPDATE g SET status = 'dnf', points = 3, completed_at = SYSUTCDATETIME()
        FROM dbo.games AS g JOIN dbo.league_hole_entries AS e ON e.game_id = g.id
        WHERE e.hole_id = ? AND g.status = 'in_progress'
        """,
        (str(hole_id),),
    )
    cursor.execute(
        """
        SELECT m.player_id
        FROM dbo.league_holes AS h
        JOIN dbo.league_members AS m ON m.league_id = h.league_id
        WHERE h.id = ? AND NOT EXISTS (
            SELECT 1 FROM dbo.league_hole_entries AS e WHERE e.hole_id = h.id AND e.player_id = m.player_id
        )
        """,
        (str(hole_id),),
    )
    for (player_id,) in cursor.fetchall():
        create_entry(cursor, hole_id, player_id, dnf=True)


def close_hole(cursor, hole_id):
    finish_unfinished(cursor, hole_id)
    outcome = standings_rules.resolve_outcome(load_entries(cursor, hole_id))
    cursor.execute(
        """
        UPDATE dbo.league_holes
        SET status = 'closed', closed_at = SYSUTCDATETIME(), outcome_kind = ?, outcome_player_id = ?, outcome_source = 'rule'
        WHERE id = ?
        """,
        (outcome.kind, outcome.player_id, str(hole_id)),
    )


def hole_row_for_standings(cursor, row, weekend):
    return {
        "number": row[1],
        "status": row[3],
        "entries": load_entries(cursor, row[0]),
        "outcome_kind": row[7],
        "outcome_player_id": str(row[8]) if row[8] else None,
        "weekend_or_holiday": weekend,
    }


def hole_view(cursor, row, league_id, player_id, members):
    hole_id, number, answer, status, selector_id, common_word, play_date, outcome_kind, outcome_player, source = row
    names = {member["id"]: member["name"] for member in members}
    rule = scoring.starting_word_rule(number)
    entries = load_entries(cursor, hole_id)
    closed = status == "closed"
    mine = entries.get(str(player_id))
    waiting = rule == scoring.StartingWordRule.PICK_COMMON and common_word is None

    players = []
    for member in members:
        entry = entries.get(member["id"])
        if entry is None:
            state = "not_started"
        else:
            state = "finished" if entry["status"] in FINISHED else "playing"
        item = {"id": member["id"], "display_name": member["name"], "state": state, "is_you": member["id"] == str(player_id)}
        # Results stay hidden until the hole closes so nobody can use them while still playing.
        if closed and entry is not None:
            item.update({"status": entry["status"], "attempts": entry["attempts"], "points": entry["points"]})
        players.append(item)

    cursor.execute(
        "SELECT TOP (1) outcome_kind, outcome_player_id, note, created_at FROM dbo.league_hole_adjudications WHERE hole_id = ? ORDER BY created_at DESC",
        (str(hole_id),),
    )
    decision = cursor.fetchone()
    view = {
        "id": str(hole_id),
        "number": number,
        "status": status,
        "phase": scoring.phase_number(number),
        "phase_slot": scoring.phase_slot(number),
        "starting_word_rule": rule.value,
        "rule_note": LAST_WORD_NOTE if rule == scoring.StartingWordRule.LAST_WORD_FIRST else None,
        "selector": {"id": str(selector_id), "display_name": names.get(str(selector_id), "A former member")},
        "common_word": common_word,
        "waiting_for_common_word": waiting and not closed,
        "play_date": play_date.isoformat(),
        "speedle_eligible": scoring.speedle_eligible(number),
        "mfc_eligible": scoring.mfc_eligible(number, scoring.is_weekend_or_public_holiday(play_date)),
        "hmo_eligible": scoring.hmo_eligible(number),
        "max_guesses": MAX_GUESSES,
        "answer": answer if closed else None,
        "you": {
            "status": mine["status"] if mine else "not_started",
            "attempts": mine["attempts"] if mine else 0,
            "points": mine["points"] if mine else None,
            "guesses": load_guesses(cursor, mine["game_id"]) if mine else [],
        },
        "players": players,
        "outcome": None,
        "needs_decision": closed and outcome_kind == "PENDING",
        "decision": None,
    }
    if closed:
        view["outcome"] = {
            "kind": outcome_kind,
            "player_id": str(outcome_player) if outcome_player else None,
            "source": source,
        }
        if decision:
            view["decision"] = {"kind": decision[0], "player_id": str(decision[1]) if decision[1] else None, "note": decision[2]}
        if outcome_kind == "PENDING":
            view["tied_player_ids"] = standings_rules.tied_leaders(entries)
    return view


def standings_payload(cursor, league_id, members):
    cursor.execute(
        """
        SELECT id, hole_number, answer, status, selector_player_id, common_word, play_date,
               outcome_kind, outcome_player_id, outcome_source
        FROM dbo.league_holes WHERE league_id = ? ORDER BY hole_number
        """,
        (str(league_id),),
    )
    rows = cursor.fetchall()
    holes = [hole_row_for_standings(cursor, row, scoring.is_weekend_or_public_holiday(row[6])) for row in rows]
    result = standings_rules.build_standings(holes, members)
    result["scoring_note"] = (
        "Golf and Skins are counted. Speedle and MFC are not scored until your league decides how they are won. "
        "Results are provisional until every hole is decided."
    )
    return result


@league_play_router.get("/holes")
def list_holes(league_id: UUID, request: Request, response: Response):
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            role = require_member(cursor, league_id, player_id)
            members = ordered_members(cursor, league_id)
            cursor.execute(
                "SELECT hole_number, status FROM dbo.league_holes WHERE league_id = ? ORDER BY hole_number DESC", (str(league_id),)
            )
            holes = [{"number": row[0], "status": row[1]} for row in cursor.fetchall()]
            current = next((hole["number"] for hole in holes if hole["status"] == "open"), None)
            next_number = (holes[0]["number"] + 1) if holes else 1
            return {
                "holes": holes,
                "current_hole": current,
                "next_hole": {
                    "number": next_number,
                    "starting_word_rule": scoring.starting_word_rule(next_number).value,
                    "selector": scoring.phase_selector(next_number, [member["id"] for member in members]),
                },
                "can_open": role == "owner" and current is None,
            }
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None


@league_play_router.post("/holes", status_code=201)
def open_hole(league_id: UUID, request: Request, response: Response):
    require_same_origin(request)
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            require_member(cursor, league_id, player_id, owner=True)
            # Lock the league so two requests can't open two holes or the same number.
            cursor.execute("SELECT id FROM dbo.leagues WITH (UPDLOCK, ROWLOCK) WHERE id = ?", (str(league_id),))
            cursor.execute("SELECT 1 FROM dbo.league_holes WHERE league_id = ? AND status = 'open'", (str(league_id),))
            if cursor.fetchone():
                raise error(409, "Finish the current hole before opening another.")
            cursor.execute("SELECT COALESCE(MAX(hole_number), 0) FROM dbo.league_holes WHERE league_id = ?", (str(league_id),))
            number = cursor.fetchone()[0] + 1
            members = ordered_members(cursor, league_id)
            selector = scoring.phase_selector(number, [member["id"] for member in members])
            zone, ruleset = league_settings(cursor, league_id)
            play_date = scoring.league_play_date(datetime.now(timezone.utc), zone)
            cursor.execute(
                "SELECT TOP (?) answer FROM dbo.league_holes WHERE league_id = ? ORDER BY hole_number DESC",
                (RECENT_ANSWERS_TO_AVOID, str(league_id)),
            )
            answer = choose_answer(row[0] for row in cursor.fetchall())
            cursor.execute(
                """
                INSERT INTO dbo.league_holes
                    (league_id, hole_number, answer, selector_player_id, play_date, ruleset_version, opened_by)
                OUTPUT inserted.hole_number
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (str(league_id), number, answer, selector, play_date, ruleset, str(player_id)),
            )
            number = cursor.fetchone()[0]
            return {"hole": hole_view(cursor, find_hole(cursor, league_id, number), league_id, player_id, members)}
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None


@league_play_router.get("/holes/{number}")
def get_hole(league_id: UUID, number: int, request: Request, response: Response):
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            require_member(cursor, league_id, player_id)
            row = find_hole(cursor, league_id, number)
            if row is None:
                raise error(404, "Hole not found.")
            return {"hole": hole_view(cursor, row, league_id, player_id, ordered_members(cursor, league_id))}
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None


@league_play_router.post("/holes/{number}/common-word")
def set_common_word(league_id: UUID, number: int, body: WordBody, request: Request, response: Response):
    require_same_origin(request)
    no_store(response)
    word = body.word.strip().lower()
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            require_member(cursor, league_id, player_id)
            row = find_hole(cursor, league_id, number, lock=True)
            if row is None:
                raise error(404, "Hole not found.")
            if row[3] != "open":
                raise error(409, "This hole is already closed.")
            if scoring.starting_word_rule(number) != scoring.StartingWordRule.PICK_COMMON:
                raise error(409, "This hole doesn't use a common starting word.")
            if str(row[4]) != str(player_id):
                raise error(403, "Only this phase's selector can pick the starting word.")
            if row[5] is not None:
                raise error(409, "The starting word has already been chosen.")
            if not is_valid_guess(word):
                raise error(422, "That word isn't in the word list.")
            cursor.execute("UPDATE dbo.league_holes SET common_word = ? WHERE id = ?", (word, str(row[0])))
            return {"hole": hole_view(cursor, find_hole(cursor, league_id, number), league_id, player_id, ordered_members(cursor, league_id))}
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None


@league_play_router.post("/holes/{number}/guesses")
def submit_guess(league_id: UUID, number: int, body: GuessBody, request: Request, response: Response):
    require_same_origin(request)
    no_store(response)
    word = body.word.strip().lower()
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            require_member(cursor, league_id, player_id)
            # The hole lock serialises guesses, closing and adjudication for this hole.
            row = find_hole(cursor, league_id, number, lock=True)
            if row is None:
                raise error(404, "Hole not found.")
            hole_id, _, answer, status, _, common_word = row[:6]
            if status != "open":
                raise error(409, "This hole is closed.")
            if scoring.starting_word_rule(number) == scoring.StartingWordRule.PICK_COMMON and common_word is None:
                raise error(409, "Waiting for the selector to pick the starting word.")

            entry = load_entries(cursor, hole_id).get(str(player_id))
            attempts = entry["attempts"] if entry else 0
            if entry and entry["status"] != "in_progress":
                raise error(409, "You've already finished this hole.")
            if body.guess_number != attempts + 1:
                raise error(409, "Your board is out of date.")
            if not is_valid_guess(word):
                raise error(422, "That word isn't in the word list.")
            if attempts == 0 and common_word is not None and word != common_word:
                raise error(422, f"Your first guess must be {common_word.upper()} this hole.")

            game_id = entry["game_id"] if entry else create_entry(cursor, hole_id, player_id)
            attempts += 1
            solved = word == answer
            finished = solved or attempts == MAX_GUESSES
            cursor.execute(
                "INSERT INTO dbo.game_guesses (game_id, guess_number, word, feedback) VALUES (?, ?, ?, ?)",
                (game_id, attempts, word, score_guess(word, answer)),
            )
            if finished:
                cursor.execute(
                    f"""
                    UPDATE dbo.games
                    SET attempts = ?, status = ?, points = ?, completed_at = SYSUTCDATETIME(), duration_ms = {ELAPSED_MS}
                    WHERE id = ?
                    """,
                    (attempts, "solved" if solved else "unsolved", scoring.golf_points(attempts, solved=solved), game_id),
                )
                # The hole closes by itself once every current member has finished.
                cursor.execute(
                    """
                    SELECT COUNT(*) FROM dbo.league_members AS m
                    WHERE m.league_id = ? AND NOT EXISTS (
                        SELECT 1 FROM dbo.league_hole_entries AS e JOIN dbo.games AS g ON g.id = e.game_id
                        WHERE e.hole_id = ? AND e.player_id = m.player_id AND g.status <> 'in_progress'
                    )
                    """,
                    (str(league_id), str(hole_id)),
                )
                if cursor.fetchone()[0] == 0:
                    close_hole(cursor, hole_id)
            else:
                cursor.execute("UPDATE dbo.games SET attempts = ? WHERE id = ?", (attempts, game_id))
            return {"hole": hole_view(cursor, find_hole(cursor, league_id, number), league_id, player_id, ordered_members(cursor, league_id))}
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None


@league_play_router.post("/holes/{number}/close")
def close_current_hole(league_id: UUID, number: int, request: Request, response: Response):
    require_same_origin(request)
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            require_member(cursor, league_id, player_id, owner=True)
            row = find_hole(cursor, league_id, number, lock=True)
            if row is None:
                raise error(404, "Hole not found.")
            if row[3] != "open":
                raise error(409, "This hole is already closed.")
            close_hole(cursor, row[0])
            return {"hole": hole_view(cursor, find_hole(cursor, league_id, number), league_id, player_id, ordered_members(cursor, league_id))}
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None


@league_play_router.post("/holes/{number}/adjudicate")
def adjudicate(league_id: UUID, number: int, body: AdjudicationBody, request: Request, response: Response):
    """The owner settles a hole the rules can't (equal attempts). Each decision is kept for audit."""
    require_same_origin(request)
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            require_member(cursor, league_id, player_id, owner=True)
            row = find_hole(cursor, league_id, number, lock=True)
            if row is None:
                raise error(404, "Hole not found.")
            if row[3] != "closed" or row[7] != "PENDING":
                raise error(409, "This hole doesn't need a decision.")
            winner_id = None
            if body.outcome == "WINNER":
                winner_id = str(body.player_id) if body.player_id else None
                if winner_id not in standings_rules.tied_leaders(load_entries(cursor, row[0])):
                    raise error(422, "Choose one of the players who finished level.")
            elif body.player_id is not None:
                raise error(422, "A tie has no winner.")
            cursor.execute(
                """
                INSERT INTO dbo.league_hole_adjudications (hole_id, actor_id, outcome_kind, outcome_player_id, note)
                VALUES (?, ?, ?, ?, ?)
                """,
                (str(row[0]), str(player_id), body.outcome, winner_id, (body.note or "").strip() or None),
            )
            cursor.execute(
                "UPDATE dbo.league_holes SET outcome_kind = ?, outcome_player_id = ?, outcome_source = 'adjudication' WHERE id = ?",
                (body.outcome, winner_id, str(row[0])),
            )
            return {"hole": hole_view(cursor, find_hole(cursor, league_id, number), league_id, player_id, ordered_members(cursor, league_id))}
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None


@league_play_router.get("/standings")
def standings(league_id: UUID, request: Request, response: Response):
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            require_member(cursor, league_id, player_id)
            members = ordered_members(cursor, league_id)
            payload = standings_payload(cursor, league_id, members)
            payload["members"] = members
            return payload
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None
