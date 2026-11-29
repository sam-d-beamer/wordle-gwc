"""The signed-in player's profile and saved hole results."""

import mssql_python
from fastapi import APIRouter, Request, Response

from auth import database_unavailable, no_store, require_player
from database import DatabaseConfigurationError, get_connection

profile_router = APIRouter()
RECENT_HOLES = 10


def utc(value):
    return value.isoformat() + "Z" if value else None


# Speed accolades: the fastest solve for each score at or under par. Only server-timed holes count
# (Daily, Solo, League); Practice is timed by the browser.
ACCOLADES = (
    (1, "fastest_hole_in_one", "Fastest hole in one"),
    (2, "fastest_eagle", "Fastest eagle"),
    (3, "fastest_birdie", "Fastest birdie"),
    (4, "fastest_par", "Fastest par"),
)
TIMED_SOLVES = """
    mode IN ('daily', 'solo', 'league') AND status = 'solved' AND attempts <= 4 AND duration_ms IS NOT NULL
"""


def accolades(personal, records):
    """personal: {attempts: (duration_ms, answer, mode, completed_at)}; records: {attempts: fastest_ms overall}."""
    result = []
    for attempts, key, label in ACCOLADES:
        if attempts not in personal:
            continue
        duration, answer, mode, completed_at = personal[attempts]
        result.append({
            "key": key,
            "label": label,
            "attempts": attempts,
            "duration_ms": duration,
            "answer": answer,
            "mode": mode,
            "achieved_at": utc(completed_at),
            # Holding the record means nobody has solved in that many guesses any faster.
            "record": duration <= records.get(attempts, duration),
        })
    return result


def load_accolades(cursor, player_id):
    cursor.execute(
        f"""
        SELECT attempts, duration_ms, answer, mode, completed_at FROM (
            SELECT attempts, duration_ms, answer, mode, completed_at,
                   ROW_NUMBER() OVER (PARTITION BY attempts ORDER BY duration_ms, completed_at) AS position
            FROM dbo.games WHERE player_id = ? AND {TIMED_SOLVES}
        ) AS best WHERE position = 1
        """,
        (player_id,),
    )
    personal = {row[0]: tuple(row[1:]) for row in cursor.fetchall()}
    if not personal:
        return []
    cursor.execute(f"SELECT attempts, MIN(duration_ms) FROM dbo.games WHERE {TIMED_SOLVES} GROUP BY attempts")
    records = {row[0]: row[1] for row in cursor.fetchall()}
    return accolades(personal, records)


def stats(row):
    played, solved, total_points, best_points = row or (0, 0, 0, None)
    return {"holes_played": played, "holes_solved": solved, "total_points": total_points, "best_points": best_points}


@profile_router.get("/profile")
def profile(request: Request, response: Response):
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player = require_player(cursor, request)
            player_id = str(player[0])
            # Daily, Practice and earlier Solo totals are kept apart: Practice is scored from what the browser sends.
            # League results belong to each league's standings.
            cursor.execute(
                """
                SELECT mode, COUNT(*),
                       COALESCE(SUM(CASE WHEN status = 'solved' THEN 1 ELSE 0 END), 0),
                       COALESCE(SUM(CAST(points AS int)), 0),
                       MIN(points)
                FROM dbo.games WHERE player_id = ? AND mode IN ('solo', 'practice', 'daily') AND status <> 'in_progress'
                GROUP BY mode
                """,
                (player_id,),
            )
            totals = {row[0]: row[1:] for row in cursor.fetchall()}
            cursor.execute(
                """
                SELECT TOP (?) id, answer, status, attempts, points, completed_at, mode, duration_ms
                FROM dbo.games WHERE player_id = ? AND status <> 'in_progress'
                ORDER BY completed_at DESC, started_at DESC
                """,
                (RECENT_HOLES, player_id),
            )
            recent = [
                {"id": str(row[0]), "answer": row[1], "status": row[2], "attempts": row[3],
                 "points": row[4], "completed_at": utc(row[5]), "mode": row[6], "duration_ms": row[7]}
                for row in cursor.fetchall()
            ]
            player_accolades = load_accolades(cursor, player_id)
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None

    return {
        "user": {"id": player_id, "display_name": player[1], "joined_at": utc(player[2])},
        "solo_stats": stats(totals.get("solo")),
        "practice_stats": stats(totals.get("practice")),
        "daily_stats": stats(totals.get("daily")),
        "recent_holes": recent,
        "accolades": player_accolades,
    }
