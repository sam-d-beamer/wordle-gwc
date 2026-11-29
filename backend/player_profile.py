"""The signed-in player's profile and saved hole results."""

import mssql_python
from fastapi import APIRouter, Request, Response

from auth import database_unavailable, no_store, require_player
from database import DatabaseConfigurationError, get_connection

profile_router = APIRouter()
RECENT_HOLES = 10


def utc(value):
    return value.isoformat() + "Z" if value else None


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
            # Solo, Daily and Practice totals are kept apart: Practice is scored from what the browser sends.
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
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None

    return {
        "user": {"id": player_id, "display_name": player[1], "joined_at": utc(player[2])},
        "stats": stats(totals.get("solo")),
        "practice_stats": stats(totals.get("practice")),
        "daily_stats": stats(totals.get("daily")),
        "recent_holes": recent,
    }
