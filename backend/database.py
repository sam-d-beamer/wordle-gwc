import os
from pathlib import Path

import mssql_python
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

# Short-lived connections: the API scales to zero and holds no state between requests.
mssql_python.pooling(enabled=False)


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
