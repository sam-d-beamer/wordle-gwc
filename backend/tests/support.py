"""Shared helpers for tests that use the real local SQL Server and a mocked Google token exchange."""

import os
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import mssql_python
from fastapi.testclient import TestClient

from database import DatabaseConfigurationError, get_connection
from main import app

APP_ORIGIN = "http://localhost:5173"
SETTINGS = {
    "GOOGLE_CLIENT_ID": "test-client.apps.googleusercontent.com",
    "GOOGLE_CLIENT_SECRET": "test-secret",
    "APP_ORIGIN": APP_ORIGIN,
    "API_ORIGIN": "http://localhost:8000",
}


def database_available():
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM dbo.player_sessions")
            cursor.fetchone()
            cursor.execute("SELECT COUNT(*) FROM dbo.games")
            cursor.fetchone()
            cursor.execute("SELECT COUNT(*) FROM dbo.leagues")
            cursor.fetchone()
            cursor.execute("SELECT COUNT(*) FROM dbo.league_series")
            cursor.fetchone()
        return True
    except (DatabaseConfigurationError, mssql_python.Error):
        return False


def seed_game(player_id, attempts, *, solved=True, mode="daily", duration_ms=None, answer="crane"):
    """Insert a finished game for a player, as an earlier Solo hole or a Daily hole without its date link."""
    points = attempts - 4 if solved else 3
    with get_connection() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO dbo.games (player_id, answer, mode, status, attempts, points, completed_at, duration_ms)
            OUTPUT inserted.id
            VALUES (?, ?, ?, ?, ?, ?, SYSUTCDATETIME(), ?)
            """,
            (player_id, answer, mode, "solved" if solved else "unsolved", attempts, points, duration_ms),
        )
        return str(cursor.fetchone()[0])


def player_id_of(client):
    return client.get("/auth/me").json()["user"]["id"]


def scalar(sql, *params):
    with get_connection() as connection, connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchone()[0]


@unittest.skipUnless(database_available(), "Local SQL Server with the migrations applied is required.")
class AccountTestCase(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ, SETTINGS)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(app, follow_redirects=False)
        self.addCleanup(self.client.close)
        self.subjects = []
        self.addCleanup(self.delete_test_players)

    def delete_test_players(self):
        with get_connection() as connection, connection.cursor() as cursor:
            player_ids = []
            for subject in self.subjects:
                cursor.execute(
                    "SELECT player_id FROM dbo.player_identities WHERE provider = 'google' AND provider_user_id = ?",
                    (subject,),
                )
                row = cursor.fetchone()
                if row is not None:
                    player_ids.append(str(row[0]))
            # Leagues (and their holes, entries and decisions) go first: they reference players without cascading.
            for player_id in player_ids:
                cursor.execute("DELETE FROM dbo.leagues WHERE created_by = ?", (player_id,))
            for player_id in player_ids:
                cursor.execute("DELETE FROM dbo.daily_games WHERE player_id = ?", (player_id,))
                cursor.execute("DELETE FROM dbo.league_members WHERE player_id = ?", (player_id,))
                cursor.execute("DELETE FROM dbo.players WHERE id = ?", (player_id,))

    def new_subject(self):
        subject = f"test-{uuid4()}"
        self.subjects.append(subject)
        return subject

    def start_login(self, client=None):
        response = (client or self.client).get("/auth/google/login")
        self.assertEqual(response.status_code, 302)
        return response, parse_qs(urlsplit(response.headers["location"]).query)

    def sign_in(self, subject, name="Ada Lovelace", client=None):
        client = client or self.client
        _, query = self.start_login(client)
        claims = {"sub": subject, "name": name}
        with patch("auth.exchange_google_code", return_value=claims):
            return client.get("/auth/google/callback", params={"state": query["state"][0], "code": "one-use-code"})

    def new_player_client(self, name="Player"):
        """A separate browser signed in as a brand new player."""
        client = TestClient(app, follow_redirects=False)
        self.addCleanup(client.close)
        self.sign_in(self.new_subject(), name=name, client=client)
        return client
