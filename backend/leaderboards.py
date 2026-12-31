"""Leaderboards built from saved, server-scored games: Overall (every player) and per league (members only).

Daily, Solo and League holes count. Practice doesn't: the browser that played it reports the result.
Lower points are better, as in golf.
"""

import mssql_python
from fastapi import APIRouter, Request, Response
from uuid import UUID

import daily
from auth import database_unavailable, no_store, require_player
from database import DatabaseConfigurationError, get_connection
from leagues import error, membership

leaderboards_router = APIRouter(prefix="/leaderboards")

SCORED_MODES = ("daily", "solo", "league")
# League results stay hidden until their hole closes, so its games don't count until then.
NOT_IN_AN_OPEN_HOLE = """NOT EXISTS (
    SELECT 1 FROM dbo.league_hole_entries AS oe JOIN dbo.league_holes AS oh ON oh.id = oe.hole_id
    WHERE oe.game_id = g.id AND oh.status = 'open'
)"""
FINISHED = "g.status IN ('solved', 'unsolved', 'dnf')"
STATS_COLUMNS = """
    COUNT(g.id),
    COALESCE(SUM(CASE WHEN g.status = 'solved' THEN 1 ELSE 0 END), 0),
    COALESCE(SUM(CAST(g.points AS int)), 0),
    MIN(g.points),
    MIN(CASE WHEN g.status = 'solved' THEN g.duration_ms END)
"""
# In a league the wrong start word scores +3 however the hole went.
LEAGUE_STATS_COLUMNS = STATS_COLUMNS.replace("g.points", "COALESCE(e.golf_points, g.points)")


def player_row(player_id, name, holes, solved, points, best, fastest, viewer_id):
    """One leaderboard line. Average is points per hole, rounded to 2 places; None before any hole."""
    return {
        "player_id": str(player_id),
        "display_name": name,
        "holes": holes,
        "solved": solved,
        "points": points if holes else None,
        "average": round(points / holes, 2) if holes else None,
        "best_points": best,
        "fastest_solve_ms": fastest,
        "is_you": str(player_id) == str(viewer_id),
    }


def ranked(rows):
    """Lowest lifetime points first; players with no holes last; then by name for a stable order."""
    return sorted(rows, key=lambda row: (row["holes"] == 0, row["points"] or 0, row["display_name"].lower(), row["player_id"]))


def today_results(cursor, day, viewer_id):
    cursor.execute(
        """
        SELECT p.id, p.display_name, g.status, g.attempts, g.points, g.duration_ms
        FROM dbo.daily_games AS d
        JOIN dbo.games AS g ON g.id = d.game_id
        JOIN dbo.players AS p ON p.id = d.player_id
        WHERE d.puzzle_date = ? AND g.status <> 'in_progress'
        ORDER BY CASE WHEN g.status = 'solved' THEN 0 ELSE 1 END, g.attempts, g.duration_ms, p.display_name
        """,
        (day,),
    )
    return [
        {"player_id": str(row[0]), "display_name": row[1], "status": row[2], "attempts": row[3], "points": row[4],
         "duration_ms": row[5], "is_you": str(row[0]) == str(viewer_id)}
        for row in cursor.fetchall()
    ]


@leaderboards_router.get("/overall")
def overall(request: Request, response: Response):
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            viewer_id = require_player(cursor, request)[0]
            cursor.execute(
                f"""
                SELECT p.id, p.display_name, {STATS_COLUMNS}
                FROM dbo.games AS g JOIN dbo.players AS p ON p.id = g.player_id
                WHERE g.mode IN ('daily', 'solo', 'league') AND {FINISHED} AND {NOT_IN_AN_OPEN_HOLE}
                GROUP BY p.id, p.display_name
                """
            )
            players = ranked([player_row(*row, viewer_id) for row in cursor.fetchall()])
            day = daily.today()
            return {
                "scope": "overall",
                "counted_modes": list(SCORED_MODES),
                "players": players,
                "today": {"date": day.isoformat(), "results": today_results(cursor, day, viewer_id)},
            }
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None


@leaderboards_router.get("/leagues/{league_id}")
def league_board(league_id: UUID, request: Request, response: Response):
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            viewer_id = require_player(cursor, request)[0]
            if membership(cursor, league_id, viewer_id) is None:
                raise error(404, "League not found.")
            cursor.execute("SELECT name FROM dbo.leagues WHERE id = ?", (str(league_id),))
            name = cursor.fetchone()[0]
            # Current members only, including those who haven't finished a hole yet.
            cursor.execute(
                f"""
                SELECT p.id, p.display_name, {LEAGUE_STATS_COLUMNS}
                FROM dbo.league_members AS m
                JOIN dbo.players AS p ON p.id = m.player_id
                LEFT JOIN dbo.league_holes AS h
                    ON h.league_id = m.league_id AND h.round_id IS NOT NULL AND h.status = 'closed'
                LEFT JOIN dbo.league_hole_entries AS e ON e.hole_id = h.id AND e.player_id = m.player_id
                LEFT JOIN dbo.games AS g ON g.id = e.game_id AND {FINISHED}
                WHERE m.league_id = ?
                GROUP BY p.id, p.display_name
                """,
                (str(league_id),),
            )
            return {
                "scope": "league",
                "league": {"id": str(league_id), "name": name},
                "counted_modes": ["league"],
                "players": ranked([player_row(*row, viewer_id) for row in cursor.fetchall()]),
            }
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None
