"""Google sign-in and opaque, database-backed player sessions."""

import base64
import hashlib
import logging
import os
import re
import secrets
from dataclasses import dataclass
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import mssql_python
import requests
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.id_token import verify_oauth2_token

from database import DatabaseConfigurationError, get_connection

logger = logging.getLogger(__name__)

auth_router = APIRouter(prefix="/auth")
profile_router = APIRouter()

SESSION_COOKIE = "wordle_session"
BROWSER_COOKIE = "google_login_browser"
SESSION_SECONDS = 30 * 24 * 60 * 60
LOGIN_SECONDS = 10 * 60
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


@dataclass(frozen=True)
class GoogleSettings:
    client_id: str
    client_secret: str
    app_origin: str
    api_origin: str

    @property
    def callback_url(self):
        return self.api_origin + "/auth/google/callback"


def configured_origin(name):
    origin = os.environ.get(name, "").strip().rstrip("/")
    try:
        parsed = urlsplit(origin)
        secure_enough = parsed.scheme == "https" or (parsed.scheme == "http" and parsed.hostname in LOCAL_HOSTS)
        valid = (
            secure_enough
            and parsed.hostname
            and parsed.port != 0
            and not (parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment)
        )
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(status_code=503, detail=f"Configure {name} for account sign-in.")
    return origin


def google_settings():
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise HTTPException(status_code=503, detail="Google sign-in is not configured.")
    return GoogleSettings(client_id, client_secret, configured_origin("APP_ORIGIN"), configured_origin("API_ORIGIN"))


def cookie_secure():
    return os.environ.get("APP_ORIGIN", "").startswith("https://")


def token_hash(value):
    return hashlib.sha256(value.encode("utf-8")).digest()


def set_cookie(response, name, value, max_age):
    response.set_cookie(name, value, max_age=max_age, secure=cookie_secure(), httponly=True, samesite="lax")


def clear_cookie(response, name):
    response.delete_cookie(name, secure=cookie_secure(), httponly=True, samesite="lax")


def no_store(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def database_unavailable(error):
    logger.warning("Account database unavailable (%s)", type(error).__name__)
    return HTTPException(status_code=503, detail="Accounts are temporarily unavailable.")


def require_same_origin(request):
    # Browser scripts cannot forge Origin, which protects cookie-authenticated writes.
    if request.headers.get("origin") != configured_origin("APP_ORIGIN"):
        raise HTTPException(status_code=403, detail="Request must come from this app.")


def current_player(cursor, request):
    token = request.cookies.get(SESSION_COOKIE, "")
    if not TOKEN_PATTERN.fullmatch(token):
        return None
    cursor.execute(
        """
        SELECT p.id, p.display_name, p.created_at
        FROM dbo.player_sessions AS s
        JOIN dbo.players AS p ON p.id = s.player_id
        WHERE s.token_hash = ? AND s.expires_at > SYSUTCDATETIME()
        """,
        (token_hash(token),),
    )
    return cursor.fetchone()


def find_or_create_player(cursor, subject, name):
    # One lock per Google identity keeps concurrent first sign-ins from creating two players.
    cursor.execute("SET NOCOUNT ON; EXEC sys.sp_getapplock ?, 'Exclusive', 'Transaction', 10000", ("google:" + subject,))
    cursor.execute(
        "SELECT player_id FROM dbo.player_identities WHERE provider = 'google' AND provider_user_id = ?",
        (subject,),
    )
    row = cursor.fetchone()
    if row:
        return str(row[0])
    player_id = str(uuid4())
    display_name = name.strip()[:80] if isinstance(name, str) and name.strip() else "Player"
    cursor.execute("INSERT INTO dbo.players (id, display_name) VALUES (?, ?)", (player_id, display_name))
    cursor.execute(
        "INSERT INTO dbo.player_identities (player_id, provider, provider_user_id) VALUES (?, 'google', ?)",
        (player_id, subject),
    )
    return player_id


def exchange_google_code(code, verifier, nonce, settings):
    """Exchange the one-use code, then verify Google's signature and claims."""
    response = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": settings.client_id,
            "client_secret": settings.client_secret,
            "redirect_uri": settings.callback_url,
            "grant_type": "authorization_code",
            "code_verifier": verifier,
        },
        timeout=10,
    )
    response.raise_for_status()
    payload = response.json()
    raw_token = payload.get("id_token") if isinstance(payload, dict) else None
    if not isinstance(raw_token, str):
        raise ValueError("Missing ID token")

    with requests.Session() as session:
        transport = GoogleRequest(session=session)

        def bounded_request(url, **kwargs):
            kwargs["timeout"] = 10
            return transport(url, **kwargs)

        try:
            claims = verify_oauth2_token(raw_token, bounded_request, settings.client_id)
        except (KeyError, TypeError) as error:
            raise ValueError("Invalid identity token") from error

    subject = claims.get("sub")
    returned_nonce = claims.get("nonce")
    if not isinstance(subject, str) or not subject.strip() or len(subject) > 255:
        raise ValueError("Invalid subject")
    if not isinstance(returned_nonce, str) or not secrets.compare_digest(returned_nonce.encode(), nonce.encode()):
        raise ValueError("Invalid nonce")
    if claims.get("azp", settings.client_id) != settings.client_id:
        raise ValueError("Invalid authorized party")
    return claims


def login_failure(settings):
    response = RedirectResponse(settings.app_origin + "/?auth_error=google", status_code=303)
    clear_cookie(response, BROWSER_COOKIE)
    return no_store(response)


@auth_router.get("/google/login")
def google_login():
    settings = google_settings()
    state, browser, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(4))
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            cursor.execute("DELETE FROM dbo.oauth_login_requests WHERE expires_at <= SYSUTCDATETIME()")
            cursor.execute(
                """
                INSERT INTO dbo.oauth_login_requests (state_hash, browser_hash, nonce, code_verifier, expires_at)
                VALUES (?, ?, ?, ?, DATEADD(second, ?, SYSUTCDATETIME()))
                """,
                (token_hash(state), token_hash(browser), nonce, verifier, LOGIN_SECONDS),
            )
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None

    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    location = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(
        {
            "client_id": settings.client_id,
            "redirect_uri": settings.callback_url,
            "response_type": "code",
            "scope": "openid profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
    )
    response = RedirectResponse(location, status_code=302)
    set_cookie(response, BROWSER_COOKIE, browser, LOGIN_SECONDS)
    return no_store(response)


@auth_router.get("/google/callback")
def google_callback(request: Request):
    settings = google_settings()
    state = request.query_params.get("state", "")
    browser = request.cookies.get(BROWSER_COOKIE, "")
    if not TOKEN_PATTERN.fullmatch(state) or not TOKEN_PATTERN.fullmatch(browser):
        return login_failure(settings)

    try:
        # Consume the attempt before contacting Google so a callback can never be replayed.
        with get_connection() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                DELETE FROM dbo.oauth_login_requests
                OUTPUT deleted.nonce, deleted.code_verifier
                WHERE state_hash = ? AND browser_hash = ? AND expires_at > SYSUTCDATETIME()
                """,
                (token_hash(state), token_hash(browser)),
            )
            attempt = cursor.fetchone()

        code = request.query_params.get("code", "")
        if attempt is None or request.query_params.get("error") or not code or len(code) > 4096:
            return login_failure(settings)

        nonce, verifier = attempt
        claims = exchange_google_code(code, verifier, nonce, settings)

        session_token = secrets.token_urlsafe(32)
        with get_connection() as connection, connection.cursor() as cursor:
            player_id = find_or_create_player(cursor, claims["sub"], claims.get("name"))
            previous = request.cookies.get(SESSION_COOKIE, "")
            if TOKEN_PATTERN.fullmatch(previous):
                cursor.execute("DELETE FROM dbo.player_sessions WHERE token_hash = ?", (token_hash(previous),))
            cursor.execute(
                "DELETE FROM dbo.player_sessions WHERE player_id = ? AND expires_at <= SYSUTCDATETIME()",
                (player_id,),
            )
            cursor.execute(
                """
                INSERT INTO dbo.player_sessions (token_hash, player_id, expires_at)
                VALUES (?, ?, DATEADD(second, ?, SYSUTCDATETIME()))
                """,
                (token_hash(session_token), player_id, SESSION_SECONDS),
            )
    except (ValueError, GoogleAuthError, requests.RequestException) as error:
        logger.warning("Google sign-in failed (%s)", type(error).__name__)
        return login_failure(settings)
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        logger.warning("Google sign-in database error (%s)", type(error).__name__)
        return login_failure(settings)

    response = RedirectResponse(settings.app_origin + "/#profile", status_code=303)
    set_cookie(response, SESSION_COOKIE, session_token, SESSION_SECONDS)
    clear_cookie(response, BROWSER_COOKIE)
    return no_store(response)


@auth_router.get("/me")
def me(request: Request, response: Response):
    try:
        google_settings()
        google_enabled = True
    except HTTPException:
        google_enabled = False

    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player = current_player(cursor, request)
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None

    if player is None and SESSION_COOKIE in request.cookies:
        clear_cookie(response, SESSION_COOKIE)
    no_store(response)
    return {
        "user": {"id": str(player[0]), "display_name": player[1]} if player else None,
        "google_enabled": google_enabled,
    }


@auth_router.post("/logout", status_code=204)
def logout(request: Request):
    require_same_origin(request)
    token = request.cookies.get(SESSION_COOKIE, "")
    if TOKEN_PATTERN.fullmatch(token):
        try:
            with get_connection() as connection, connection.cursor() as cursor:
                cursor.execute("DELETE FROM dbo.player_sessions WHERE token_hash = ?", (token_hash(token),))
        except (DatabaseConfigurationError, mssql_python.Error) as error:
            raise database_unavailable(error) from None

    response = Response(status_code=204)
    clear_cookie(response, SESSION_COOKIE)
    return no_store(response)


@profile_router.get("/profile")
def profile(request: Request, response: Response):
    try:
        with get_connection() as connection, connection.cursor() as cursor:
            player = current_player(cursor, request)
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        raise database_unavailable(error) from None

    no_store(response)
    if player is None:
        raise HTTPException(status_code=401, detail="Sign in to view your profile.", headers=dict(response.headers))
    return {"user": {"id": str(player[0]), "display_name": player[1], "joined_at": player[2].isoformat() + "Z"}}
