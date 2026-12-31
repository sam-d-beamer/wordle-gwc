"""Leagues: create, join by code, and see members. league_play.py runs the competition inside one."""

import logging
import secrets
from uuid import UUID
from zoneinfo import ZoneInfoNotFoundError, ZoneInfo

import mssql_python
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from auth import NO_STORE, database_unavailable, no_store, require_player, require_same_origin
from database import DatabaseConfigurationError, get_connection
from holiday_calendars import CALENDARS, DEFAULT_CALENDAR

logger = logging.getLogger(__name__)

leagues_router = APIRouter(prefix="/leagues")

DEFAULT_TIMEZONE = "Australia/Sydney"
# No 0, 1, I or O so codes are easy to read out loud.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
MAX_OWNED_LEAGUES = 5
MAX_MEMBERS = 30


class CreateLeague(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    timezone: str = Field(default=DEFAULT_TIMEZONE, max_length=64)
    # 'daily' plays the day's NYT Wordle; 'random' plays a word picked by the server.
    word_source: str = Field(pattern="^(daily|random)$")
    holiday_calendar: str = Field(default=DEFAULT_CALENDAR, max_length=16)


class JoinLeague(BaseModel):
    code: str = Field(min_length=1, max_length=32)


def new_join_code():
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def normalise_code(value):
    return "".join(value.split()).upper().replace("-", "")


def valid_timezone(name):
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return False
    return True


def error(status, detail):
    return HTTPException(status_code=status, detail=detail, headers=NO_STORE)


def league_summary(row):
    return {
        "id": str(row[0]),
        "name": row[1],
        "role": row[2],
        "member_count": row[3],
        "timezone": row[4],
        "ruleset_version": row[5],
        "word_source": row[6],
    }


def daily_league(cursor, player_id):
    """The one league this player is in that uses the day's word, or None."""
    cursor.execute(
        """
        SELECT l.id, l.name FROM dbo.league_members AS m JOIN dbo.leagues AS l ON l.id = m.league_id
        WHERE m.player_id = ? AND l.word_source = 'daily'
        """,
        (str(player_id),),
    )
    row = cursor.fetchone()
    return {"id": str(row[0]), "name": row[1]} if row else None


def require_no_daily_league(cursor, player_id):
    """Call with the player's row locked, so two requests can't both pass."""
    if league := daily_league(cursor, player_id):
        raise error(409, f"You're already in {league['name']}, which plays the day's word. You can only be in one league that does.")


def membership(cursor, league_id, player_id, *, lock=False):
    hint = " WITH (UPDLOCK, ROWLOCK)" if lock else ""
    cursor.execute(
        f"SELECT role FROM dbo.league_members{hint} WHERE league_id = ? AND player_id = ?",
        (str(league_id), str(player_id)),
    )
    row = cursor.fetchone()
    return row[0] if row else None


def league_detail(cursor, league_id, player_id, role):
    cursor.execute(
        "SELECT id, name, join_code, timezone, ruleset_version, created_at, word_source, holiday_calendar FROM dbo.leagues WHERE id = ?",
        (str(league_id),),
    )
    league = cursor.fetchone()
    cursor.execute(
        """
        SELECT p.id, p.display_name, m.role, m.joined_at
        FROM dbo.league_members AS m
        JOIN dbo.players AS p ON p.id = m.player_id
        WHERE m.league_id = ?
        ORDER BY m.joined_at, p.id
        """,
        (str(league_id),),
    )
    members = [
        {
            "id": str(row[0]),
            "display_name": row[1],
            "role": row[2],
            "joined_at": row[3].isoformat() + "Z",
            "is_you": str(row[0]) == str(player_id),
        }
        for row in cursor.fetchall()
    ]
    return {
        "id": str(league[0]),
        "name": league[1],
        "timezone": league[3],
        "ruleset_version": league[4],
        "word_source": league[6],
        "holiday_calendar": league[7],
        "holiday_calendar_name": CALENDARS[league[7]][0],
        "created_at": league[5].isoformat() + "Z",
        "role": role,
        "members": members,
        "member_count": len(members),
        # Only members can see the code, so players can invite others.
        "join_code": league[2],
    }


@leagues_router.get("")
def my_leagues(request: Request, response: Response):
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            cursor.execute(
                """
                SELECT l.id, l.name, m.role,
                       (SELECT COUNT(*) FROM dbo.league_members AS c WHERE c.league_id = l.id),
                       l.timezone, l.ruleset_version, l.word_source
                FROM dbo.league_members AS m
                JOIN dbo.leagues AS l ON l.id = m.league_id
                WHERE m.player_id = ?
                ORDER BY l.name, l.id
                """,
                (str(player_id),),
            )
            return {"leagues": [league_summary(row) for row in cursor.fetchall()]}
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None


@leagues_router.get("/options")
def league_options():
    """The public-holiday calendars a new league can follow."""
    return {
        "holiday_calendars": [{"code": code, "name": calendar[0]} for code, calendar in CALENDARS.items()],
        "default_holiday_calendar": DEFAULT_CALENDAR,
    }


@leagues_router.post("", status_code=201)
def create_league(body: CreateLeague, request: Request, response: Response):
    require_same_origin(request)
    no_store(response)
    name = " ".join(body.name.split())
    if not name:
        raise error(422, "Give the league a name.")
    if not valid_timezone(body.timezone):
        raise error(422, "That timezone isn't recognised.")
    if body.holiday_calendar not in CALENDARS:
        raise error(422, "That public-holiday calendar isn't available.")
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            # Serialise this player's league creation so the ownership limit can't be raced.
            cursor.execute("SELECT id FROM dbo.players WITH (UPDLOCK, ROWLOCK) WHERE id = ?", (str(player_id),))
            cursor.execute("SELECT COUNT(*) FROM dbo.leagues WHERE created_by = ?", (str(player_id),))
            if cursor.fetchone()[0] >= MAX_OWNED_LEAGUES:
                raise error(409, f"You can own up to {MAX_OWNED_LEAGUES} leagues.")
            if body.word_source == "daily":
                require_no_daily_league(cursor, player_id)

            for _ in range(10):
                code = new_join_code()
                cursor.execute("SELECT 1 FROM dbo.leagues WHERE join_code = ?", (code,))
                if cursor.fetchone() is None:
                    break
            else:
                raise error(503, "Could not create a league code. Please try again.")

            cursor.execute(
                """
                INSERT INTO dbo.leagues (name, join_code, timezone, created_by, word_source, holiday_calendar)
                OUTPUT inserted.id
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, code, body.timezone, str(player_id), body.word_source, body.holiday_calendar),
            )
            league_id = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO dbo.league_members (league_id, player_id, role) VALUES (?, ?, 'owner')",
                (str(league_id), str(player_id)),
            )
            return {"league": league_detail(cursor, league_id, player_id, "owner")}
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None


@leagues_router.post("/join")
def join_league(body: JoinLeague, request: Request, response: Response):
    require_same_origin(request)
    no_store(response)
    code = normalise_code(body.code)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            if len(code) != CODE_LENGTH:
                raise error(404, "No league has that code.")
            # Locking the league row serialises joins, so the member cap holds under concurrency.
            cursor.execute("SELECT id, word_source FROM dbo.leagues WITH (UPDLOCK, ROWLOCK) WHERE join_code = ?", (code,))
            league = cursor.fetchone()
            if league is None:
                raise error(404, "No league has that code.")
            league_id = league[0]
            role = membership(cursor, league_id, player_id, lock=True)
            if role is None:
                cursor.execute("SELECT COUNT(*) FROM dbo.league_members WHERE league_id = ?", (str(league_id),))
                if cursor.fetchone()[0] >= MAX_MEMBERS:
                    raise error(409, "That league is full.")
                if league[1] == "daily":
                    cursor.execute("SELECT id FROM dbo.players WITH (UPDLOCK, ROWLOCK) WHERE id = ?", (str(player_id),))
                    require_no_daily_league(cursor, player_id)
                cursor.execute(
                    "INSERT INTO dbo.league_members (league_id, player_id) VALUES (?, ?)",
                    (str(league_id), str(player_id)),
                )
                role = "member"
            # Joining twice is harmless: the player just gets the league back.
            return {"league": league_detail(cursor, league_id, player_id, role)}
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None


@leagues_router.get("/{league_id}")
def get_league(league_id: UUID, request: Request, response: Response):
    no_store(response)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            role = membership(cursor, league_id, player_id)
            # Non-members can't tell a private league from one that doesn't exist.
            if role is None:
                raise error(404, "League not found.")
            return {"league": league_detail(cursor, league_id, player_id, role)}
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None


@leagues_router.post("/{league_id}/leave", status_code=204)
def leave_league(league_id: UUID, request: Request):
    require_same_origin(request)
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = require_player(cursor, request)[0]
            role = membership(cursor, league_id, player_id, lock=True)
            if role is None:
                raise error(404, "League not found.")
            if role == "owner":
                raise error(409, "The owner can't leave their league.")
            # Someone who has started today's hole counts towards its result, so they stay until it closes.
            cursor.execute(
                """
                SELECT 1 FROM dbo.league_holes AS h JOIN dbo.league_hole_entries AS e ON e.hole_id = h.id
                WHERE h.league_id = ? AND h.status = 'open' AND e.player_id = ?
                """,
                (str(league_id), str(player_id)),
            )
            if cursor.fetchone():
                raise error(409, "You can leave once today's hole is finished.")
            cursor.execute(
                "DELETE FROM dbo.league_members WHERE league_id = ? AND player_id = ?",
                (str(league_id), str(player_id)),
            )
    except (DatabaseConfigurationError, mssql_python.Error) as exc:
        raise database_unavailable(exc) from None
    return Response(status_code=204, headers=NO_STORE)
