"""Pooled connections are reused between requests without carrying one request's state into the next."""

import unittest

import anyio
import mssql_python

from database import POOL_IDLE_SECONDS, POOL_SIZE, get_connection
from support import database_available


def fresh_pool():
    # Earlier tests leave several idle connections in the pool, and any of them could be handed out next.
    # Starting from an empty pool means the connection a test closes is the one it gets back.
    mssql_python.pooling(enabled=False)
    mssql_python.pooling(max_size=POOL_SIZE, idle_timeout=POOL_IDLE_SECONDS)


# A date no real puzzle will have, for a row that must never be saved.
UNSAVED_DATE = "2999-01-01"


def scalar(cursor, sql):
    cursor.execute(sql)
    return cursor.fetchone()[0]


@unittest.skipUnless(database_available(), "The local SQL Server is not available.")
class ConnectionPoolTests(unittest.TestCase):
    def setUp(self):
        fresh_pool()

    def test_a_closed_connection_is_reused(self):
        with get_connection() as connection, connection.cursor() as cursor:
            first = scalar(cursor, "SELECT @@SPID")
        with get_connection() as connection, connection.cursor() as cursor:
            second = scalar(cursor, "SELECT @@SPID")

        self.assertEqual(first, second)

    def test_every_request_thread_can_hold_a_connection(self):
        # The driver fails instead of waiting when the pool is full, so it needs a slot per FastAPI worker thread.
        async def thread_limit():
            return anyio.to_thread.current_default_thread_limiter().total_tokens

        threads = anyio.run(thread_limit)
        self.assertGreaterEqual(POOL_SIZE, threads)
        held = []
        try:
            for _ in range(threads):
                held.append(get_connection())
        finally:
            for connection in held:
                connection.close()
        self.assertEqual(len(held), threads)

    def test_a_reused_connection_starts_clean(self):
        connection = get_connection()
        cursor = connection.cursor()
        spid = scalar(cursor, "SELECT @@SPID")
        cursor.execute("SET LOCK_TIMEOUT 1234")
        cursor.execute("CREATE TABLE #leftover (id int)")
        cursor.execute(f"INSERT INTO dbo.daily_puzzles (puzzle_date, answer, source) VALUES ('{UNSAVED_DATE}', 'crane', 'nyt')")
        # Close without committing, as a request that fails part-way through would.
        cursor.close()
        connection.close()

        with get_connection() as connection, connection.cursor() as cursor:
            self.assertEqual(scalar(cursor, "SELECT @@SPID"), spid, "the test needs the same pooled connection")
            self.assertEqual(scalar(cursor, f"SELECT COUNT(*) FROM dbo.daily_puzzles WHERE puzzle_date = '{UNSAVED_DATE}'"), 0)
            self.assertEqual(scalar(cursor, "SELECT @@LOCK_TIMEOUT"), -1)
            self.assertIsNone(scalar(cursor, "SELECT OBJECT_ID('tempdb..#leftover')"))


if __name__ == "__main__":
    unittest.main()
