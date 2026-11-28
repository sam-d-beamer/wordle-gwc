"""Apply the SQL migrations in database/migrations to the configured database.

Run from the backend directory: uv run --locked python migrate.py [--create-database]

Every migration records itself in dbo.schema_migrations and is safe to run again.
--create-database also creates the database first; it only works with the local SQL Server login.
"""

import argparse
import sys
import time
from pathlib import Path

import mssql_python

from database import DatabaseConfigurationError, get_connection

MIGRATIONS = Path(__file__).resolve().parent.parent / "database" / "migrations"


def connect_with_retry(database, attempts=30):
    for attempt in range(attempts):
        try:
            return get_connection(database)
        except (DatabaseConfigurationError, mssql_python.Error):
            if attempt == attempts - 1:
                raise
            time.sleep(2)


def create_database():
    connection = connect_with_retry("master")
    connection.autocommit = True
    with connection, connection.cursor() as cursor:
        cursor.execute("IF DB_ID(N'wordle-gwc') IS NULL CREATE DATABASE [wordle-gwc]")


def apply_migrations():
    files = sorted(MIGRATIONS.glob("*.sql"))
    if not files:
        raise SystemExit(f"No migrations found in {MIGRATIONS}")
    connection = connect_with_retry("wordle-gwc")
    # Each script manages its own transaction.
    connection.autocommit = True
    with connection, connection.cursor() as cursor:
        for path in files:
            cursor.execute(path.read_text(encoding="utf-8"))
            while cursor.nextset():
                pass
            print(f"Applied {path.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--create-database", action="store_true", help="create wordle-gwc first (local login only)")
    arguments = parser.parse_args()
    if arguments.create_database:
        create_database()
    apply_migrations()
    return 0


if __name__ == "__main__":
    sys.exit(main())
