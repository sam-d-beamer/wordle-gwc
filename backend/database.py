import os
from pathlib import Path

import mssql_python
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

# Reuse connections between requests. Opening a new encrypted connection to Azure SQL (with a managed-identity
# token) costs about a quarter of a second, which would otherwise be paid on every API call. Closing a pooled
# connection rolls back anything uncommitted, and the driver resets it before handing it out again. Idle
# connections close after 10 minutes, well inside Azure SQL's 30-minute idle cut-off.
#
# The driver raises an error rather than waiting when the pool is full, so it must hold one connection for each
# request FastAPI can run at once: its thread pool allows 40, in one uvicorn process, and each request uses one
# connection. Azure SQL Basic allows 300 sessions.
POOL_SIZE = 40
POOL_IDLE_SECONDS = 600
mssql_python.pooling(max_size=POOL_SIZE, idle_timeout=POOL_IDLE_SECONDS)


class DatabaseConfigurationError(RuntimeError):
    """The local SQL Server connection settings are missing or invalid."""


def get_connection(database="wordle-gwc"):
    server = os.getenv("WORDLE_GWC_DB_SERVER")
    if server:
        # Azure uses the Container App's managed identity. Set WORDLE_GWC_DB_AUTH=ActiveDirectoryDefault to run
        # migrate.py from a workstation as whoever is signed in to the Azure CLI.
        authentication = os.getenv("WORDLE_GWC_DB_AUTH", "ActiveDirectoryMSI")
        if authentication not in ("ActiveDirectoryMSI", "ActiveDirectoryDefault"):
            raise DatabaseConfigurationError("WORDLE_GWC_DB_AUTH must be ActiveDirectoryMSI or ActiveDirectoryDefault.")
        return mssql_python.connect(
            server=server,
            database=database,
            authentication=authentication,
            encrypt="yes",
            trust_server_certificate="no",
            timeout=60,
        )

    password = os.getenv("WORDLE_GWC_DB_PASSWORD")
    if not password:
        raise DatabaseConfigurationError("Set WORDLE_GWC_DB_PASSWORD for the local database.")

    try:
        port = int(os.getenv("WORDLE_GWC_DB_PORT") or "1433")
    except ValueError:
        raise DatabaseConfigurationError("WORDLE_GWC_DB_PORT must be a number.") from None

    if not 1 <= port <= 65535:
        raise DatabaseConfigurationError("WORDLE_GWC_DB_PORT must be between 1 and 65535.")

    # This connection always uses the local Docker SQL Server's self-signed certificate.
    return mssql_python.connect(
        server=f"127.0.0.1,{port}",
        database=database,
        uid="sa",
        pwd=password,
        encrypt="yes",
        trust_server_certificate="yes",
        timeout=5,
    )
