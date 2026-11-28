import logging

import mssql_python
from fastapi import FastAPI, HTTPException

from database import DatabaseConfigurationError, get_connection

app = FastAPI(title="Wordle Golf API")
logger = logging.getLogger(__name__)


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
