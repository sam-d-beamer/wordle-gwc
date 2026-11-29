import logging
import os

import mssql_python
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from auth import auth_router
from daily import daily_router, practice_router
from database import DatabaseConfigurationError, get_connection
from games import games_router
from leaderboards import leaderboards_router
from leagues import leagues_router
from league_play import league_play_router
from player_profile import profile_router

app = FastAPI(title="Wordle Golf API")
logger = logging.getLogger(__name__)

# The browser calls this API directly from the frontend origin and sends the session cookie.
if app_origin := os.getenv("APP_ORIGIN", "").strip().rstrip("/"):
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[app_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        # Each JSON POST from the frontend needs a CORS preflight, which is an extra round trip to the API.
        # Let browsers remember the answer for two hours (the most Chromium allows) instead of the default 10 minutes.
        max_age=7200,
    )

app.include_router(auth_router)
app.include_router(daily_router)
app.include_router(practice_router)
app.include_router(games_router)
app.include_router(leaderboards_router)
app.include_router(leagues_router)
app.include_router(league_play_router)
app.include_router(profile_router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    try:
        with get_connection() as connection:
            connection.timeout = 5
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
    except (DatabaseConfigurationError, mssql_python.Error) as error:
        logger.warning("Database readiness check failed (%s)", type(error).__name__)
        raise HTTPException(status_code=503, detail="Database unavailable.") from None

    return {"status": "ready"}
