import copy
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

from database import get_connection
from main import app
from support import APP_ORIGIN, AccountTestCase, scalar

ORIGIN = {"Origin": APP_ORIGIN}
MISSES = ["about", "above", "actor", "adapt", "admit", "adopt"]


class GamesTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        answer = patch("games.choose_answer", return_value="crane")
        answer.start()
        self.addCleanup(answer.stop)

    def start(self, client=None):
        return (client or self.client).post("/games", headers=ORIGIN)

    def guess(self, game, word, number, client=None):
        return (client or self.client).post(
            f"/games/{game['id']}/guesses", json={"word": word, "guess_number": number}, headers=ORIGIN
        )

    def test_games_require_a_signed_in_player_and_the_app_origin(self):
        self.assertEqual(self.client.get("/games/current").status_code, 401)
        self.assertEqual(self.start().status_code, 401)
        self.sign_in(self.new_subject())
        self.assertEqual(self.client.post("/games", headers={"Origin": "https://evil.example"}).status_code, 403)
        self.assertEqual(self.client.post("/games").status_code, 403)

    def test_starting_a_hole_hides_the_answer_and_reuses_the_unfinished_hole(self):
        self.sign_in(self.new_subject())

        first = self.start().json()["game"]
        again = self.start().json()["game"]

        self.assertEqual(first["status"], "in_progress")
        self.assertIsNone(first["answer"])
        self.assertEqual(first["guesses"], [])
        self.assertEqual(again["id"], first["id"])
        self.assertEqual(self.client.get("/games/current").json()["game"]["id"], first["id"])
        self.assertNotIn("crane", self.client.get("/games/current").text)

    def test_concurrent_starts_create_one_hole(self):
        self.sign_in(self.new_subject())
        cookies = self.client.cookies

        def start():
            with TestClient(app, follow_redirects=False) as browser:
                browser.cookies = copy.copy(cookies)
                return browser.post("/games", headers=ORIGIN).json()["game"]["id"]

        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(lambda _: start(), range(4)))

        self.assertEqual(len(set(ids)), 1)

    def test_guesses_are_scored_by_the_server_including_repeated_letters(self):
        self.sign_in(self.new_subject())
        with patch("games.choose_answer", return_value="apple"):
            game = self.start().json()["game"]

        result = self.guess(game, "allee", 1).json()["game"]

        self.assertEqual(result["status"], "in_progress")
        self.assertEqual(result["guesses"][0]["word"], "allee")
        self.assertEqual(result["guesses"][0]["feedback"], ["correct", "present", "absent", "absent", "correct"])

    def test_invalid_words_and_out_of_date_boards_are_rejected_without_saving(self):
        self.sign_in(self.new_subject())
        game = self.start().json()["game"]

        for word in ("zzzzz", "cran", "cranes", "12345"):
            self.assertEqual(self.guess(game, word, 1).status_code, 422, word)
        self.assertEqual(self.guess(game, "about", 2).status_code, 409)
        self.assertEqual(self.client.post(f"/games/{game['id']}/guesses", json={"word": "about"}, headers=ORIGIN)
                         .status_code, 422)

        self.assertEqual(self.client.get("/games/current").json()["game"]["guesses"], [])

    def test_a_retried_guess_is_not_applied_twice(self):
        self.sign_in(self.new_subject())
        game = self.start().json()["game"]

        self.assertEqual(self.guess(game, "about", 1).status_code, 200)
        self.assertEqual(self.guess(game, "about", 1).status_code, 409)

        self.assertEqual(scalar("SELECT COUNT(*) FROM dbo.game_guesses WHERE game_id = ?", game["id"]), 1)

    def test_concurrent_identical_guesses_are_applied_once(self):
        self.sign_in(self.new_subject())
        game = self.start().json()["game"]
        cookies = self.client.cookies

        def submit():
            with TestClient(app, follow_redirects=False) as browser:
                browser.cookies = copy.copy(cookies)
                return self.guess(game, "about", 1, client=browser).status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = sorted(pool.map(lambda _: submit(), range(4)))

        self.assertEqual(statuses, [200, 409, 409, 409])

    def test_solving_saves_the_result_and_reveals_the_answer(self):
        self.sign_in(self.new_subject())
        game = self.start().json()["game"]
        self.guess(game, "about", 1)
        self.guess(game, "above", 2)

        finished = self.guess(game, "crane", 3).json()["game"]

        self.assertEqual(finished["status"], "solved")
        self.assertEqual(finished["points"], -1)
        self.assertEqual(finished["answer"], "crane")
        self.assertIsNone(self.client.get("/games/current").json()["game"])
        self.assertEqual(self.guess(game, "about", 4).status_code, 409)

        profile = self.client.get("/profile").json()
        self.assertEqual(profile["stats"], {"holes_played": 1, "holes_solved": 1, "total_points": -1, "best_points": -1})
        self.assertEqual(profile["recent_holes"][0]["answer"], "crane")
        self.assertEqual(profile["recent_holes"][0]["attempts"], 3)

    def test_six_misses_end_the_hole_unsolved_for_three_points(self):
        self.sign_in(self.new_subject())
        game = self.start().json()["game"]

        for number, word in enumerate(MISSES, start=1):
            result = self.guess(game, word, number).json()["game"]

        self.assertEqual(result["status"], "unsolved")
        self.assertEqual(result["points"], 3)
        self.assertEqual(result["answer"], "crane")
        stats = self.client.get("/profile").json()["stats"]
        self.assertEqual((stats["holes_played"], stats["holes_solved"], stats["total_points"]), (1, 0, 3))

    def test_a_new_hole_can_be_started_after_finishing(self):
        self.sign_in(self.new_subject())
        first = self.start().json()["game"]
        self.guess(first, "crane", 1)

        second = self.start().json()["game"]

        self.assertNotEqual(second["id"], first["id"])
        self.assertEqual(second["guesses"], [])

    def test_players_cannot_read_or_play_each_others_holes(self):
        owner = self.new_player_client("Owner")
        other = self.new_player_client("Other")
        game = self.start(owner).json()["game"]
        self.guess(game, "about", 1, client=owner)

        self.assertEqual(other.get(f"/games/{game['id']}").status_code, 404)
        self.assertEqual(self.guess(game, "crane", 2, client=other).status_code, 404)
        self.assertIsNone(other.get("/games/current").json()["game"])
        self.assertEqual(len(owner.get(f"/games/{game['id']}").json()["game"]["guesses"]), 1)
        self.assertEqual(other.get("/profile").json()["stats"]["holes_played"], 0)

    def test_a_finished_hole_records_how_long_it_took(self):
        self.sign_in(self.new_subject())
        game = self.start().json()["game"]

        playing = self.guess(game, "about", 1).json()["game"]
        solved = self.guess(game, "crane", 2).json()["game"]

        self.assertIsNone(playing["duration_ms"])
        self.assertGreaterEqual(solved["duration_ms"], 0)
        with self.assertRaises(Exception):
            with get_connection() as connection, connection.cursor() as cursor:
                cursor.execute("UPDATE dbo.games SET duration_ms = -1 WHERE id = ?", (game["id"],))

    def test_database_rejects_inconsistent_results(self):
        self.sign_in(self.new_subject())
        game = self.start().json()["game"]

        with self.assertRaises(Exception):
            with get_connection() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE dbo.games SET status = 'solved', attempts = 3, points = 5, completed_at = SYSUTCDATETIME()"
                    " WHERE id = ?",
                    (game["id"],),
                )


if __name__ == "__main__":
    unittest.main()
