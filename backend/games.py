"""Saved games. Solo holes are played on the server, which holds the answer, validates every guess and
scores the result. Signed-in Practice is played in the browser and saved here once it finishes."""

import logging
from uuid import UUID

import mssql_python
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from auth import NO_STORE, database_unavailable, no_store, require_player, require_same_origin
from database import DatabaseConfigurationError, get_connection
from wordle import MAX_GUESSES, WORD_PATTERN, choose_answer, hole_points, is_valid_guess, score_guess

logger = logging.getLogger(__name__)

games_router = APIRouter(prefix="/games")
FEEDBACK_NAMES = {"c": "correct", "p": "present", "a": "absent"}
# Server-measured time from the start of the hole to now, for the guess that finishes it.
ELAPSED_MS = "CAST(LEAST(DATEDIFF_BIG(millisecond, started_at, SYSUTCDATETIME()), 2147483647) AS int)"
# The longest a browser-timed Practice hole can claim (a day).
MAX_PRACTICE_MS = 24 * 60 * 60 * 1000
RECENT_ANSWERS_TO_AVOID = 150


class GuessRequest(BaseModel):
    word: str = Field(min_length=1, max_length=32)
    # The guess the client believes it is submitting, so a retried request can't be applied twice.
    guess_number: int = Field(ge=1, le=MAX_GUESSES)


class PracticeResult(BaseModel):
    # Made by the browser for each Practice hole, so a retried save is recognised instead of saved twice.
    client_ref: UUID
    answer: str = Field(min_length=1, max_length=32)
    guesses: list[str] = Field(min_length=1, max_length=MAX_GUESSES)
    # Measured by the browser from the board appearing to the last guess.
    duration_ms: int | None = Field(default=None, ge=0, le=MAX_PRACTICE_MS)


def game_view(game, guesses, mode="solo"):
    game_id, status, points, answer = game[0], game[1], game[3], game[4]
    duration_ms = game[5] if len(game) > 5 else None
    finished = status != "in_progress"
    return {
        "id": str(game_id),
        "mode": mode,
        "status": status,
        "max_guesses": MAX_GUESSES,
        "points": points,
        "duration_ms": duration_ms,
        "answer": answer if finished else None,
        "guesses": [
            {"word": word, "feedback": [FEEDBACK_NAMES[letter] for letter in feedback]} for word, feedback in guesses
        ],
    }


def load_game(cursor, game_id, player_id, *, lock=False):
    # Scoping by player means another player's hole is indistinguishable from a missing one. League games
    # are only played through their league, and Practice games are never played on the server.
    hint = " WITH (UPDLOCK, ROWLOCK)" if lock else ""
    cursor.execute(
        f"SELECT id, status, attempts, points, answer, duration_ms FROM dbo.games{hint} WHERE id = ? AND player_id = ? AND mode = 'solo'",
        (str(game_id), str(player_id)),
    )
    return cursor.fetchone()


def load_guesses(cursor, game_id):
    cursor.execute("SELECT word, feedback FROM dbo.game_guesses WHERE game_id = ? ORDER BY guess_number", (str(game_id),))
    return [(row[0], row[1]) for row in cursor.fetchall()]


def apply_guess(cursor, game, word, guess_number):
    """Validate, score and save one guess on a locked (id, status, attempts, points, answer) game row.

    The answer always counts as a valid guess, even if a daily answer is missing from the word list.
    """
    game_id, status, attempts, _, answer = game[:5]
    if status != "in_progress":
        raise HTTPException(status_code=409, detail="This hole is already finished.", headers=NO_STORE)
    if guess_number != attempts + 1:
        raise HTTPException(status_code=409, detail="Your board is out of date.", headers=NO_STORE)
    if word != answer and not is_valid_guess(word):
        raise HTTPException(status_code=422, detail="That word isn't in the word list.", headers=NO_STORE)

    attempts += 1
    solved = word == answer
    cursor.execute(
        "INSERT INTO dbo.game_guesses (game_id, guess_number, word, feedback) VALUES (?, ?, ?, ?)",
        (str(game_id), attempts, word, score_guess(word, answer)),
    )
    if solved or attempts == MAX_GUESSES:
        cursor.execute(
            f"""
            UPDATE dbo.games
            SET attempts = ?, status = ?, points = ?, completed_at = SYSUTCDATETIME(), duration_ms = {ELAPSED_MS}
            WHERE id = ?
            """,
            (attempts, "solved" if solved else "unsolved", hole_points(solved, attempts), str(game_id)),
        )
    else:
        cursor.execute("UPDATE dbo.games SET attempts = ? WHERE id = ?", (attempts, str(game_id)))


def find_in_progress(cursor, player_id):
    cursor.execute(
        "SELECT id, status, attempts, points, answer, duration_ms FROM dbo.games WHERE player_id = ? AND mode = 'solo' AND status = 'in_progress'",
        (str(player_id),),
    )
    return cursor.fetchone()


@games_router.get("/current")
def current_game(request: Request, response: Response):
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            game = find_in_progress(cursor, player_id)
            return {"game": game_view(game, load_guesses(cursor, game[0])) if game else None}
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None


@games_router.post("")
def start_game(request: Request, response: Response):
    require_same_origin(request)
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            # Serialise starts for this player; the unique index is the backstop.
            cursor.execute("SELECT id FROM dbo.players WITH (UPDLOCK, ROWLOCK) WHERE id = ?", (str(player_id),))
            game = find_in_progress(cursor, player_id)
            if game is None:
                cursor.execute(
                    "SELECT TOP (?) answer FROM dbo.games WHERE player_id = ? ORDER BY started_at DESC",
                    (RECENT_ANSWERS_TO_AVOID, str(player_id)),
                )
                answer = choose_answer(row[0] for row in cursor.fetchall())
                cursor.execute(
                    "INSERT INTO dbo.games (player_id, answer, mode) OUTPUT inserted.id VALUES (?, ?, 'solo')",
                    (str(player_id), answer),
                )
                game = load_game(cursor, cursor.fetchone()[0], player_id)
            return {"game": game_view(game, load_guesses(cursor, game[0]))}
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None


def practice_result(answer, guesses):
    """Re-score a finished Practice hole. Returns (status, attempts, points, feedback) or raises 422."""
    def invalid(detail):
        return HTTPException(status_code=422, detail=detail, headers=NO_STORE)

    if not WORD_PATTERN.fullmatch(answer):
        raise invalid("That isn't a Practice answer.")
    for index, word in enumerate(guesses, start=1):
        if word != answer and not is_valid_guess(word):
            raise invalid("That word isn't in the word list.")
        if word == answer and index != len(guesses):
            raise invalid("A solved hole has no guesses after the answer.")
    solved = guesses[-1] == answer
    if not solved and len(guesses) != MAX_GUESSES:
        raise invalid("Only finished Practice holes are saved.")
    attempts = len(guesses)
    return ("solved" if solved else "unsolved"), attempts, hole_points(solved, attempts), [score_guess(word, answer) for word in guesses]


@games_router.post("/practice")
def save_practice(result: PracticeResult, request: Request, response: Response):
    """Practice is played in the browser so it never waits for the API. The server re-scores the guesses it
    is sent, but the browser knew the answer, so Practice results stay separate from Solo and League."""
    require_same_origin(request)
    no_store(response)
    answer = result.answer.strip().lower()
    guesses = [word.strip().lower() for word in result.guesses]
    status, attempts, points, feedback = practice_result(answer, guesses)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            # Practice words are past NYT answers (stored when fetched) or words from the word list.
            if not is_valid_guess(answer):
                cursor.execute("SELECT 1 FROM dbo.daily_puzzles WHERE answer = ?", (answer,))
                if cursor.fetchone() is None:
                    raise HTTPException(status_code=422, detail="That isn't a Practice answer.", headers=NO_STORE)
            # Serialise saves for this player so a retry finds the first save; the unique index is the backstop.
            cursor.execute("SELECT id FROM dbo.players WITH (UPDLOCK, ROWLOCK) WHERE id = ?", (str(player_id),))
            cursor.execute(
                "SELECT id, status, attempts, points, answer, duration_ms FROM dbo.games WHERE player_id = ? AND client_ref = ?",
                (str(player_id), str(result.client_ref)),
            )
            game = cursor.fetchone()
            if game is None:
                cursor.execute(
                    """
                    INSERT INTO dbo.games
                        (player_id, answer, mode, client_ref, status, attempts, points, completed_at, duration_ms)
                    OUTPUT inserted.id, inserted.status, inserted.attempts, inserted.points, inserted.answer,
                           inserted.duration_ms
                    VALUES (?, ?, 'practice', ?, ?, ?, ?, SYSUTCDATETIME(), ?)
                    """,
                    (str(player_id), answer, str(result.client_ref), status, attempts, points, result.duration_ms),
                )
                game = cursor.fetchone()
                for number, (word, letters) in enumerate(zip(guesses, feedback), start=1):
                    cursor.execute(
                        "INSERT INTO dbo.game_guesses (game_id, guess_number, word, feedback) VALUES (?, ?, ?, ?)",
                        (str(game[0]), number, word, letters),
                    )
                response.status_code = 201
            return {"game": game_view(game, load_guesses(cursor, game[0]), mode="practice")}
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None


@games_router.get("/{game_id}")
def get_game(game_id: UUID, request: Request, response: Response):
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            game = load_game(cursor, game_id, player_id)
            if game is None:
                raise HTTPException(status_code=404, detail="Hole not found.", headers=NO_STORE)
            return {"game": game_view(game, load_guesses(cursor, game[0]))}
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None


@games_router.post("/{game_id}/guesses")
def submit_guess(game_id: UUID, guess: GuessRequest, request: Request, response: Response):
    require_same_origin(request)
    no_store(response)
    word = guess.word.strip().lower()
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            # The row lock serialises concurrent guesses for one hole.
            game = load_game(cursor, game_id, player_id, lock=True)
            if game is None:
                raise HTTPException(status_code=404, detail="Hole not found.", headers=NO_STORE)
            apply_guess(cursor, game, word, guess.guess_number)
            return {"game": game_view(load_game(cursor, game_id, player_id), load_guesses(cursor, game_id))}
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None
