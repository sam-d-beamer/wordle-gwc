"""Solo holes: the server holds the answer, validates every guess and scores the result."""

import logging
from uuid import UUID

import mssql_python
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from auth import NO_STORE, database_unavailable, no_store, require_player, require_same_origin
from database import DatabaseConfigurationError, get_connection
from wordle import MAX_GUESSES, choose_answer, hole_points, is_valid_guess, score_guess

logger = logging.getLogger(__name__)

games_router = APIRouter(prefix="/games")
FEEDBACK_NAMES = {"c": "correct", "p": "present", "a": "absent"}
RECENT_ANSWERS_TO_AVOID = 150


class GuessRequest(BaseModel):
    word: str = Field(min_length=1, max_length=32)
    # The guess the client believes it is submitting, so a retried request can't be applied twice.
    guess_number: int = Field(ge=1, le=MAX_GUESSES)


def game_view(game, guesses):
    game_id, status, points, answer = game[0], game[1], game[3], game[4]
    finished = status != "in_progress"
    return {
        "id": str(game_id),
        "status": status,
        "max_guesses": MAX_GUESSES,
        "points": points,
        "answer": answer if finished else None,
        "guesses": [
            {"word": word, "feedback": [FEEDBACK_NAMES[letter] for letter in feedback]} for word, feedback in guesses
        ],
    }


def load_game(cursor, game_id, player_id, *, lock=False):
    # Scoping by player means another player's hole is indistinguishable from a missing one.
    hint = " WITH (UPDLOCK, ROWLOCK)" if lock else ""
    cursor.execute(
        f"SELECT id, status, attempts, points, answer FROM dbo.games{hint} WHERE id = ? AND player_id = ?",
        (str(game_id), str(player_id)),
    )
    return cursor.fetchone()


def load_guesses(cursor, game_id):
    cursor.execute("SELECT word, feedback FROM dbo.game_guesses WHERE game_id = ? ORDER BY guess_number", (str(game_id),))
    return [(row[0], row[1]) for row in cursor.fetchall()]


def find_in_progress(cursor, player_id):
    cursor.execute(
        "SELECT id, status, attempts, points, answer FROM dbo.games WHERE player_id = ? AND status = 'in_progress'",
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
                    "INSERT INTO dbo.games (player_id, answer) OUTPUT inserted.id VALUES (?, ?)",
                    (str(player_id), answer),
                )
                game = load_game(cursor, cursor.fetchone()[0], player_id)
            return {"game": game_view(game, load_guesses(cursor, game[0]))}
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
            _, status, attempts, _, answer = game
            if status != "in_progress":
                raise HTTPException(status_code=409, detail="This hole is already finished.", headers=NO_STORE)
            if guess.guess_number != attempts + 1:
                raise HTTPException(status_code=409, detail="Your board is out of date.", headers=NO_STORE)
            if not is_valid_guess(word):
                raise HTTPException(status_code=422, detail="That word isn't in the word list.", headers=NO_STORE)

            feedback = score_guess(word, answer)
            attempts += 1
            solved = word == answer
            finished = solved or attempts == MAX_GUESSES
            cursor.execute(
                "INSERT INTO dbo.game_guesses (game_id, guess_number, word, feedback) VALUES (?, ?, ?, ?)",
                (str(game_id), attempts, word, feedback),
            )
            if finished:
                cursor.execute(
                    """
                    UPDATE dbo.games
                    SET attempts = ?, status = ?, points = ?, completed_at = SYSUTCDATETIME()
                    WHERE id = ?
                    """,
                    (attempts, "solved" if solved else "unsolved", hole_points(solved, attempts), str(game_id)),
                )
            else:
                cursor.execute("UPDATE dbo.games SET attempts = ? WHERE id = ?", (attempts, str(game_id)))
            return {"game": game_view(load_game(cursor, game_id, player_id), load_guesses(cursor, game_id))}
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None
