import copy
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from unittest.mock import Mock, patch

import requests
from fastapi.testclient import TestClient

import daily
from database import get_connection
from main import app
from support import APP_ORIGIN, AccountTestCase, scalar

ORIGIN = {"Origin": APP_ORIGIN}
# Far from any real day so the tests never touch a puzzle players use.
DAY = date(1990, 1, 1)
NEXT_DAY = date(1990, 1, 2)
PAST = date(1989, 12, 31)


class DailyTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.day = DAY
        self.addCleanup(self.delete_test_puzzles)
        today = patch("daily.today", side_effect=lambda: self.day)
        today.start()
        self.addCleanup(today.stop)
        self.fetch = patch("daily.fetch_nyt_puzzle", return_value=("crane", 1234)).start()
        self.addCleanup(patch.stopall)

    def delete_test_puzzles(self):
        with get_connection() as connection, connection.cursor() as cursor:
            for day in (DAY, NEXT_DAY, PAST):
                cursor.execute("SELECT game_id FROM dbo.daily_games WHERE puzzle_date = ?", (day,))
                game_ids = [str(row[0]) for row in cursor.fetchall()]
                cursor.execute("DELETE FROM dbo.daily_games WHERE puzzle_date = ?", (day,))
                for game_id in game_ids:
                    cursor.execute("DELETE FROM dbo.games WHERE id = ?", (game_id,))
                cursor.execute("DELETE FROM dbo.daily_puzzles WHERE puzzle_date = ?", (day,))

    def start(self, client=None):
        return (client or self.client).post("/daily", headers=ORIGIN)

    def guess(self, word, number, day=DAY, client=None):
        return (client or self.client).post(
            f"/daily/{day.isoformat()}/guesses", json={"word": word, "guess_number": number}, headers=ORIGIN
        )

    def test_daily_requires_a_signed_in_player_and_the_app_origin(self):
        self.assertEqual(self.client.get("/daily").status_code, 401)
        self.assertEqual(self.start().status_code, 401)
        self.sign_in(self.new_subject())
        self.assertEqual(self.client.post("/daily", headers={"Origin": "https://evil.example"}).status_code, 403)
        self.assertEqual(self.client.post("/daily").status_code, 403)

    def test_the_word_is_fetched_once_per_day_and_stays_hidden(self):
        self.sign_in(self.new_subject())

        first = self.client.get("/daily").json()
        self.client.get("/daily")
        game = self.start().json()["game"]

        self.assertEqual(first, {"date": "1990-01-01", "game": None, "league": None})
        self.assertEqual(self.fetch.call_count, 1)
        self.assertEqual(scalar("SELECT answer FROM dbo.daily_puzzles WHERE puzzle_date = ?", DAY), "crane")
        self.assertEqual((game["mode"], game["status"], game["answer"]), ("daily", "in_progress", None))

    def test_an_unavailable_word_is_reported_and_nothing_is_stored(self):
        self.sign_in(self.new_subject())
        self.fetch.side_effect = daily.PuzzleUnavailable("down")

        self.assertEqual(self.client.get("/daily").status_code, 503)
        self.assertEqual(self.start().status_code, 503)
        self.assertEqual(scalar("SELECT COUNT(*) FROM dbo.daily_puzzles WHERE puzzle_date = ?", DAY), 0)

        self.fetch.side_effect = None
        self.assertEqual(self.start().status_code, 200)

    def test_one_daily_hole_per_player_per_day_even_when_started_concurrently(self):
        self.sign_in(self.new_subject())
        self.client.get("/daily")
        cookies = self.client.cookies

        def submit():
            with TestClient(app, follow_redirects=False) as browser:
                browser.cookies = copy.copy(cookies)
                return self.start(browser).json()["game"]["id"]

        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = set(pool.map(lambda _: submit(), range(4)))

        self.assertEqual(len(ids), 1)
        self.assertEqual(self.start().json()["game"]["id"], ids.pop())

    def test_guesses_are_scored_and_a_solved_hole_reveals_the_answer_and_counts_on_profile(self):
        self.sign_in(self.new_subject())
        self.start()

        self.assertEqual(self.guess("zzzzz", 1).status_code, 422)
        self.assertEqual(self.guess("about", 2).status_code, 409)
        playing = self.guess("about", 1).json()["game"]
        solved = self.guess("crane", 2).json()["game"]

        self.assertIsNone(playing["answer"])
        self.assertEqual((solved["status"], solved["points"], solved["answer"]), ("solved", -2, "crane"))
        self.assertEqual(self.guess("crane", 3).status_code, 409)
        profile = self.client.get("/profile").json()
        self.assertEqual((profile["daily_stats"]["holes_played"], profile["daily_stats"]["total_points"]), (1, -2))
        self.assertEqual(profile["solo_stats"]["holes_played"], 0)
        self.assertEqual(profile["recent_holes"][0]["mode"], "daily")

    def test_the_answer_is_always_a_valid_guess_even_outside_the_word_list(self):
        self.fetch.return_value = ("xyzzy", None)
        self.sign_in(self.new_subject())
        self.start()

        self.assertEqual(self.guess("xyzzy", 1).json()["game"]["status"], "solved")

    def test_a_new_day_starts_a_new_hole_and_closes_yesterdays(self):
        self.sign_in(self.new_subject())
        yesterday = self.start().json()["game"]
        self.guess("about", 1)

        self.day = NEXT_DAY
        self.assertEqual(self.guess("crane", 2, day=DAY).status_code, 409)
        today = self.start().json()

        self.assertEqual(today["date"], "1990-01-02")
        self.assertNotEqual(today["game"]["id"], yesterday["id"])
        self.assertEqual(self.fetch.call_count, 2)

    def test_players_cannot_play_each_others_daily_hole(self):
        owner = self.new_player_client("Owner")
        other = self.new_player_client("Other")
        game = self.start(owner).json()["game"]

        self.assertEqual(self.guess("about", 1, client=other).status_code, 404)
        self.assertIsNone(other.get("/daily").json()["game"])


    def test_guesses_are_scored_by_the_server_including_repeated_letters(self):
        self.fetch.return_value = ("apple", None)
        self.sign_in(self.new_subject())
        self.start()

        game = self.guess("paper", 1).json()["game"]

        self.assertEqual(game["guesses"][0]["feedback"], ["present", "present", "correct", "present", "absent"])

    def test_six_misses_end_the_hole_unsolved_for_three_points(self):
        self.sign_in(self.new_subject())
        self.start()

        for number, word in enumerate(["about", "above", "actor", "adapt", "admit", "adopt"], start=1):
            game = self.guess(word, number).json()["game"]

        self.assertEqual((game["status"], game["points"], game["answer"]), ("unsolved", 3, "crane"))

    def test_concurrent_identical_guesses_are_applied_once(self):
        self.sign_in(self.new_subject())
        game = self.start().json()["game"]
        cookies = self.client.cookies

        def submit():
            with TestClient(app, follow_redirects=False) as browser:
                browser.cookies = copy.copy(cookies)
                return self.guess("about", 1, client=browser).status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = sorted(pool.map(lambda _: submit(), range(4)))

        self.assertEqual(statuses, [200, 409, 409, 409])
        self.assertEqual(scalar("SELECT COUNT(*) FROM dbo.game_guesses WHERE game_id = ?", game["id"]), 1)

    def test_the_database_rejects_inconsistent_results_and_negative_times(self):
        self.sign_in(self.new_subject())
        game = self.start().json()["game"]

        for sql in (
            "UPDATE dbo.games SET status = 'solved', attempts = 3, points = 5, completed_at = SYSUTCDATETIME() WHERE id = ?",
            "UPDATE dbo.games SET status = 'solved', attempts = 3, points = -1, completed_at = SYSUTCDATETIME(), duration_ms = -1 WHERE id = ?",
            "UPDATE dbo.games SET status = 'dnf', points = 3, completed_at = SYSUTCDATETIME() WHERE id = ?",
        ):
            with self.subTest(sql=sql), self.assertRaises(Exception):
                with get_connection() as connection, connection.cursor() as cursor:
                    cursor.execute(sql, (game["id"],))

    def test_a_start_time_that_rounded_past_the_finish_records_zero_instead_of_failing(self):
        self.sign_in(self.new_subject())
        game = self.start().json()["game"]
        with get_connection() as connection, connection.cursor() as cursor:
            cursor.execute("UPDATE dbo.games SET started_at = DATEADD(second, 5, SYSUTCDATETIME()) WHERE id = ?", (game["id"],))

        solved = self.guess("crane", 1)

        self.assertEqual(solved.status_code, 200, solved.text)
        self.assertEqual(solved.json()["game"]["duration_ms"], 0)

    def test_daily_holes_record_how_long_they_took(self):
        self.sign_in(self.new_subject())
        self.start()
        self.assertIsNone(self.guess("about", 1).json()["game"]["duration_ms"])

        solved = self.guess("crane", 2).json()["game"]

        self.assertGreaterEqual(solved["duration_ms"], 0)
        self.assertEqual(self.client.get("/profile").json()["recent_holes"][0]["duration_ms"], solved["duration_ms"])

    def test_practice_words_are_past_nyt_words_fetched_once(self):
        with patch("daily.random_past_date", return_value=PAST):
            first = self.client.get("/practice/word")
            second = self.client.get("/practice/word")

        self.assertEqual(first.json(), {"date": "1989-12-31", "answer": "crane"})
        self.assertEqual(second.json(), first.json())
        self.assertEqual(self.fetch.call_count, 1)
        self.assertEqual(self.fetch.call_args.args[0], PAST)

    def test_practice_words_fall_back_to_stored_words_when_the_nyt_is_down(self):
        self.fetch.side_effect = daily.PuzzleUnavailable("down")
        with patch("daily.random_past_date", return_value=PAST):
            self.assertEqual(self.client.get("/practice/word").status_code, 503)

        with get_connection() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO dbo.daily_puzzles (puzzle_date, answer, source) VALUES (?, 'slate', 'nyt')", (PAST,))
        with patch("daily.random_past_date", return_value=date(1989, 6, 1)),              patch("daily.ensure_puzzle", side_effect=daily.unavailable()):
            word = self.client.get("/practice/word").json()

        self.assertLess(date.fromisoformat(word["date"]), DAY)
        self.assertEqual(len(word["answer"]), 5)

    def test_a_practice_hole_with_an_nyt_answer_outside_the_word_list_can_be_saved(self):
        self.fetch.return_value = ("xyzzy", None)
        self.sign_in(self.new_subject())
        with patch("daily.random_past_date", return_value=PAST):
            self.client.get("/practice/word")

        body = {"answer": "xyzzy", "guesses": ["about", "xyzzy"], "duration_ms": 41000}
        saved = self.client.post("/games/practice", json={"client_ref": "a1b2c3d4-0000-0000-0000-000000000001", **body}, headers=ORIGIN)
        unknown = self.client.post(
            "/games/practice", json={"client_ref": "a1b2c3d4-0000-0000-0000-000000000002", **body, "answer": "qzqzq",
                                     "guesses": ["qzqzq"]}, headers=ORIGIN)

        self.assertEqual(saved.status_code, 201, saved.text)
        self.assertEqual((saved.json()["game"]["points"], saved.json()["game"]["duration_ms"]), (-2, 41000))
        self.assertEqual(unknown.status_code, 422)


class PracticeDateTests(unittest.TestCase):
    def test_random_past_dates_are_between_the_first_nyt_word_and_yesterday(self):
        day = date(2026, 11, 29)
        first, last = Mock(randrange=lambda n: 0), Mock(randrange=lambda n: n - 1)
        self.assertEqual(daily.random_past_date(day, first), daily.NYT_FIRST_DATE)
        self.assertEqual(daily.random_past_date(day, last), date(2026, 11, 28))


class FetchTests(unittest.TestCase):
    def respond(self, payload=None, error=None):
        response = Mock()
        response.raise_for_status.side_effect = error
        response.json.return_value = payload
        return patch("daily.requests.get", return_value=response)

    def test_a_good_response_gives_the_lowercase_answer_and_id(self):
        with self.respond({"print_date": "1990-01-01", "solution": "CRANE", "id": 7}) as get:
            self.assertEqual(daily.fetch_nyt_puzzle(DAY), ("crane", 7))
        self.assertIn("1990-01-01.json", get.call_args.args[0])

    def test_wrong_dates_bad_answers_and_http_errors_are_unavailable(self):
        for payload, error in (
            ({"print_date": "1990-01-02", "solution": "crane"}, None),
            ({"print_date": "1990-01-01", "solution": "cranes"}, None),
            ({"print_date": "1990-01-01"}, None),
            ([], None),
            (None, requests.HTTPError("404")),
        ):
            with self.respond(payload, error), self.assertRaises(daily.PuzzleUnavailable):
                daily.fetch_nyt_puzzle(DAY)


if __name__ == "__main__":
    unittest.main()
