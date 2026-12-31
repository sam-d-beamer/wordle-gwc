"""The daily hole: everyone plays the NYT Wordle word for the day, once, scored by the server.

The word is fetched from the NYT the first time anyone needs it for a date and stored in dbo.daily_puzzles,
so the API makes at most one NYT request per day and never sends the answer to the browser before the
hole is finished. If the NYT can't be reached there is no stand-in word: the daily hole is unavailable.
"""

import logging
import random
import re
from datetime import date, datetime, timedelta, timezone

import mssql_python
import requests
from fastapi import APIRouter, HTTPException, Request, Response

import league_scoring as scoring
from auth import NO_STORE, database_unavailable, no_store, require_player, require_same_origin
from database import DatabaseConfigurationError, get_connection
from games import GuessRequest, apply_guess, game_view, load_guesses
from leagues import daily_league

logger = logging.getLogger(__name__)

daily_router = APIRouter(prefix="/daily")

# The day turns over at midnight in Sydney for every player, like the league default.
DAILY_TIMEZONE = "Australia/Sydney"
NYT_URL = "https://www.nytimes.com/svc/wordle/v2/{}.json"
ANSWER_PATTERN = re.compile(r"[a-z]{5}")


class PuzzleUnavailable(Exception):
    """The NYT word for the day could not be fetched or didn't look right."""


def today():
    return scoring.league_play_date(datetime.now(timezone.utc), DAILY_TIMEZONE)


def fetch_nyt_puzzle(day):
    """Return (answer, nyt_id) for the date, or raise PuzzleUnavailable."""
    try:
        response = requests.get(NYT_URL.format(day.isoformat()), timeout=10, headers={"User-Agent": "wordle-gwc"})
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as error:
        raise PuzzleUnavailable(type(error).__name__) from None
    if not isinstance(data, dict) or data.get("print_date") != day.isoformat():
        raise PuzzleUnavailable("unexpected date")
    answer = data.get("solution")
    if not isinstance(answer, str) or not ANSWER_PATTERN.fullmatch(answer.lower()):
        raise PuzzleUnavailable("unexpected solution")
    source_id = data.get("id")
    return answer.lower(), source_id if isinstance(source_id, int) else None


def unavailable():
    return HTTPException(status_code=503, detail="Today's word isn't available yet. Try again soon.", headers=NO_STORE)


def ensure_puzzle(cursor, day):
    """The stored answer for the date, fetching and storing it on first use. Once stored it never changes."""
    cursor.execute("SELECT answer FROM dbo.daily_puzzles WHERE puzzle_date = ?", (day,))
    row = cursor.fetchone()
    if row:
        return row[0]
    try:
        answer, source_id = fetch_nyt_puzzle(day)
    except PuzzleUnavailable as error:
        logger.warning("Daily puzzle for %s unavailable (%s)", day, error)
        raise unavailable() from None
    # Concurrent first requests both fetch; the range lock lets exactly one insert.
    cursor.execute(
        """
        INSERT INTO dbo.daily_puzzles (puzzle_date, answer, source, source_id)
        SELECT ?, ?, 'nyt', ?
        WHERE NOT EXISTS (SELECT 1 FROM dbo.daily_puzzles WITH (UPDLOCK, HOLDLOCK) WHERE puzzle_date = ?)
        """,
        (day, answer, source_id, day),
    )
    cursor.execute("SELECT answer FROM dbo.daily_puzzles WHERE puzzle_date = ?", (day,))
    return cursor.fetchone()[0]


def find_daily_game(cursor, day, player_id, *, lock=False):
    hint = " WITH (UPDLOCK, ROWLOCK)" if lock else ""
    cursor.execute(
        f"""
        SELECT g.id, g.status, g.attempts, g.points, g.answer, g.duration_ms
        FROM dbo.daily_games AS d JOIN dbo.games AS g{hint} ON g.id = d.game_id
        WHERE d.puzzle_date = ? AND d.player_id = ?
        """,
        (day, str(player_id)),
    )
    return cursor.fetchone()


def daily_view(cursor, day, game, league=None):
    view = game_view(game, load_guesses(cursor, game[0]), "daily") if game else None
    return {"date": day.isoformat(), "game": view, "league": league}


def league_in_play(cursor, player_id, day):
    """The player's league that is using the day's word, which they play there instead of in Daily."""
    league = daily_league(cursor, player_id)
    if league is None:
        return None
    cursor.execute(
        "SELECT 1 FROM dbo.league_series WHERE league_id = ? AND completed_at IS NULL AND starts_on <= ?",
        (league["id"], day),
    )
    return league if cursor.fetchone() else None


def played_in_a_league(cursor, player_id, day):
    cursor.execute(
        """
        SELECT 1 FROM dbo.league_hole_entries AS e
        JOIN dbo.league_holes AS h ON h.id = e.hole_id
        JOIN dbo.leagues AS l ON l.id = h.league_id
        WHERE e.player_id = ? AND h.play_date = ? AND l.word_source = 'daily'
        """,
        (str(player_id), day),
    )
    return cursor.fetchone() is not None


@daily_router.get("")
def get_daily(request: Request, response: Response):
    no_store(response)
    day = today()
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            game = find_daily_game(cursor, day, player_id)
            # A Daily hole started before the league came into play can still be finished here.
            league = None if game else league_in_play(cursor, player_id, day)
            if league is None:
                ensure_puzzle(cursor, day)
            return daily_view(cursor, day, game, league)
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None


@daily_router.post("")
def start_daily(request: Request, response: Response):
    require_same_origin(request)
    no_store(response)
    day = today()
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            answer = ensure_puzzle(cursor, day)
            # Serialise starts for this player; the daily_games primary key is the backstop.
            cursor.execute("SELECT id FROM dbo.players WITH (UPDLOCK, ROWLOCK) WHERE id = ?", (str(player_id),))
            game = find_daily_game(cursor, day, player_id)
            if game is None:
                if league := league_in_play(cursor, player_id, day):
                    raise HTTPException(status_code=409, detail=f"Play today's word in {league['name']}.", headers=NO_STORE)
                if played_in_a_league(cursor, player_id, day):
                    raise HTTPException(status_code=409, detail="You've already played today's word in a league.", headers=NO_STORE)
                cursor.execute(
                    "INSERT INTO dbo.games (player_id, answer, mode) OUTPUT inserted.id VALUES (?, ?, 'daily')",
                    (str(player_id), answer),
                )
                game_id = str(cursor.fetchone()[0])
                cursor.execute(
                    "INSERT INTO dbo.daily_games (puzzle_date, player_id, game_id) VALUES (?, ?, ?)",
                    (day, str(player_id), game_id),
                )
                game = find_daily_game(cursor, day, player_id)
            return daily_view(cursor, day, game)
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None


@daily_router.post("/{puzzle_date}/guesses")
def submit_daily_guess(puzzle_date: date, guess: GuessRequest, request: Request, response: Response):
    require_same_origin(request)
    no_store(response)
    day = today()
    word = guess.word.strip().lower()
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            game = find_daily_game(cursor, puzzle_date, player_id, lock=True)
            if game is None:
                raise HTTPException(status_code=404, detail="Hole not found.", headers=NO_STORE)
            if puzzle_date != day:
                raise HTTPException(status_code=409, detail="A new day has started. Reload for today's word.", headers=NO_STORE)
            apply_guess(cursor, game, word, guess.guess_number)
            return daily_view(cursor, day, find_daily_game(cursor, day, player_id))
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None


# Practice plays a random past NYT word. Today's and future words are never handed out, so Practice
# can't reveal the Daily answer. Each date is fetched once and kept, like the daily word.
practice_router = APIRouter(prefix="/practice")
NYT_FIRST_DATE = date(2021, 6, 19)


def random_past_date(day, rng=random):
    return NYT_FIRST_DATE + timedelta(days=rng.randrange((day - NYT_FIRST_DATE).days))


@practice_router.get("/word")
def practice_word(response: Response):
    """A past daily word for Practice. Guests can use it, so it needs no session."""
    no_store(response)
    day = today()
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            pick = random_past_date(day)
            try:
                answer = ensure_puzzle(cursor, pick)
            except HTTPException:
                # The NYT is unreachable: fall back to any past word already stored.
                cursor.execute(
                    "SELECT TOP (1) puzzle_date, answer FROM dbo.daily_puzzles WHERE puzzle_date < ? ORDER BY NEWID()",
                    (day,),
                )
                row = cursor.fetchone()
                if row is None:
                    raise
                pick, answer = row
            return {"date": pick.isoformat(), "answer": answer}
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None
