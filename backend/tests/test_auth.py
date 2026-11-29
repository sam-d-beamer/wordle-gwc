import importlib
import os
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import requests
from fastapi.testclient import TestClient

import auth
from database import get_connection
from main import app
from support import APP_ORIGIN, AccountTestCase, scalar


class AccountTests(AccountTestCase):
    def test_login_redirects_to_google_with_pkce_and_a_browser_cookie(self):
        response, query = self.start_login()

        self.assertTrue(response.headers["location"].startswith("https://accounts.google.com/o/oauth2/v2/auth?"))
        self.assertEqual(query["redirect_uri"], ["http://localhost:8000/auth/google/callback"])
        self.assertEqual(query["scope"], ["openid profile"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_sign_in_creates_a_player_and_a_session_that_survives_new_requests(self):
        subject = self.new_subject()

        response = self.sign_in(subject)

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], APP_ORIGIN + "/#profile")
        me = self.client.get("/auth/me").json()
        self.assertEqual(me["user"]["display_name"], "Ada Lovelace")
        self.assertTrue(me["google_enabled"])
        profile = self.client.get("/profile").json()["user"]
        self.assertEqual(profile["id"], me["user"]["id"])
        self.assertTrue(profile["joined_at"].endswith("Z"))

    def test_signing_in_again_reuses_the_same_player(self):
        subject = self.new_subject()
        self.sign_in(subject)
        first = self.client.get("/auth/me").json()["user"]["id"]

        with TestClient(app, follow_redirects=False) as second_browser:
            self.sign_in(subject, name="Renamed", client=second_browser)
            second = second_browser.get("/auth/me").json()["user"]

        self.assertEqual(second["id"], first)
        self.assertEqual(second["display_name"], "Ada Lovelace")

    def test_concurrent_first_sign_ins_create_one_player(self):
        subject = self.new_subject()

        def sign_in():
            with TestClient(app, follow_redirects=False) as browser:
                return self.sign_in(subject, client=browser).status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(lambda _: sign_in(), range(4)))

        self.assertEqual(statuses, [303] * 4)
        count = scalar(
            "SELECT COUNT(*) FROM dbo.player_identities WHERE provider = 'google' AND provider_user_id = ?", subject
        )
        self.assertEqual(count, 1)

    def test_callback_cannot_be_replayed_or_used_from_another_browser(self):
        subject = self.new_subject()
        _, query = self.start_login()
        state = query["state"][0]
        claims = {"sub": subject, "name": "Ada"}

        with TestClient(app, follow_redirects=False) as other_browser:
            with patch("auth.exchange_google_code", return_value=claims):
                stolen = other_browser.get("/auth/google/callback", params={"state": state, "code": "code"})
        with patch("auth.exchange_google_code", return_value=claims) as exchange:
            first = self.client.get("/auth/google/callback", params={"state": state, "code": "code"})
            replay = self.client.get("/auth/google/callback", params={"state": state, "code": "code"})

        self.assertIn("auth_error=google", stolen.headers["location"])
        self.assertEqual(first.headers["location"], APP_ORIGIN + "/#profile")
        self.assertIn("auth_error=google", replay.headers["location"])
        exchange.assert_called_once()

    def test_failed_google_exchange_redirects_without_a_session(self):
        _, query = self.start_login()

        with patch("auth.exchange_google_code", side_effect=ValueError("Invalid nonce")):
            response = self.client.get("/auth/google/callback", params={"state": query["state"][0], "code": "code"})
        cancelled = self.client.get("/auth/google/callback", params={"error": "access_denied"})

        self.assertIn("auth_error=google", response.headers["location"])
        self.assertIn("auth_error=google", cancelled.headers["location"])
        self.assertIsNone(self.client.get("/auth/me").json()["user"])

    def test_google_network_failure_redirects_without_a_session(self):
        _, query = self.start_login()

        with patch("auth.exchange_google_code", side_effect=requests.ConnectionError()):
            response = self.client.get("/auth/google/callback", params={"state": query["state"][0], "code": "code"})

        self.assertIn("auth_error=google", response.headers["location"])

    def test_profile_requires_a_session(self):
        response = self.client.get("/profile")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.client.cookies.set(auth.SESSION_COOKIE, "x" * 43)
        self.assertEqual(self.client.get("/profile").status_code, 401)

    def test_logout_requires_the_app_origin_and_ends_the_session(self):
        self.sign_in(self.new_subject())

        forged = self.client.post("/auth/logout", headers={"Origin": "https://evil.example"})
        self.assertEqual(forged.status_code, 403)
        self.assertIsNotNone(self.client.get("/auth/me").json()["user"])

        response = self.client.post("/auth/logout", headers={"Origin": APP_ORIGIN})

        self.assertEqual(response.status_code, 204)
        self.assertIsNone(self.client.get("/auth/me").json()["user"])
        self.assertEqual(self.client.get("/profile").status_code, 401)

    def test_expired_sessions_are_rejected(self):
        self.sign_in(self.new_subject())
        player_id = self.client.get("/auth/me").json()["user"]["id"]
        with get_connection() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE dbo.player_sessions
                SET created_at = DATEADD(hour, -2, SYSUTCDATETIME()), expires_at = DATEADD(hour, -1, SYSUTCDATETIME())
                WHERE player_id = ?
                """,
                (player_id,),
            )

        self.assertIsNone(self.client.get("/auth/me").json()["user"])

    def test_google_sign_in_is_reported_unavailable_when_unconfigured(self):
        with patch.dict(os.environ, {"GOOGLE_CLIENT_SECRET": ""}):
            self.assertFalse(self.client.get("/auth/me").json()["google_enabled"])
            self.assertEqual(self.client.get("/auth/google/login").status_code, 503)

class CorsTests(unittest.TestCase):
    def test_only_the_frontend_origin_is_allowed_with_credentials(self):
        with patch.dict(os.environ, {"APP_ORIGIN": APP_ORIGIN}), patch.dict(sys.modules):
            sys.modules.pop("main", None)
            configured_app = importlib.import_module("main").app

        with TestClient(configured_app) as client:
            allowed = client.get("/health", headers={"Origin": APP_ORIGIN})
            other = client.get("/health", headers={"Origin": "https://evil.example"})
            preflight = client.options(
                "/games/1/guesses",
                headers={
                    "Origin": APP_ORIGIN,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type",
                },
            )

        self.assertEqual(allowed.headers["access-control-allow-origin"], APP_ORIGIN)
        self.assertEqual(allowed.headers["access-control-allow-credentials"], "true")
        self.assertNotIn("access-control-allow-origin", other.headers)
        self.assertEqual(preflight.status_code, 200)
        self.assertIn("content-type", preflight.headers["access-control-allow-headers"].lower())
        # Browsers can skip the preflight round trip for two hours.
        self.assertEqual(preflight.headers["access-control-max-age"], "7200")


if __name__ == "__main__":
    unittest.main()
