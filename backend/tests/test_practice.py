import copy
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from main import app
from support import APP_ORIGIN, AccountTestCase, scalar

ORIGIN = {"Origin": APP_ORIGIN}
MISSES = ["about", "above", "actor", "adapt", "admit", "adopt"]


class PracticeTests(AccountTestCase):
    def save(self, guesses, answer="apple", client_ref=None, client=None, headers=ORIGIN):
        body = {"client_ref": str(client_ref or uuid4()), "answer": answer, "guesses": guesses}
        return (client or self.client).post("/games/practice", json=body, headers=headers)

    def test_saving_practice_requires_a_signed_in_player_and_the_app_origin(self):
        self.assertEqual(self.save(["apple"]).status_code, 401)
        self.sign_in(self.new_subject())
        self.assertEqual(self.save(["apple"], headers={"Origin": "https://evil.example"}).status_code, 403)
        self.assertEqual(self.save(["apple"], headers={}).status_code, 403)

    def test_the_server_rescores_a_finished_practice_hole_including_repeated_letters(self):
        self.sign_in(self.new_subject())

        response = self.save(["paper", "apple"])
        game = response.json()["game"]

        self.assertEqual(response.status_code, 201)
        self.assertEqual((game["mode"], game["status"], game["points"], game["answer"]), ("practice", "solved", -2, "apple"))
        # PAPER against APPLE: one P is in place, the other P and the A and E are present elsewhere.
        self.assertEqual(game["guesses"][0]["feedback"], ["present", "present", "correct", "present", "absent"])
        self.assertEqual(scalar("SELECT mode FROM dbo.games WHERE id = ?", game["id"]), "practice")
        self.assertEqual(scalar("SELECT COUNT(*) FROM dbo.game_guesses WHERE game_id = ?", game["id"]), 2)

        unsolved = self.save(MISSES).json()["game"]
        self.assertEqual((unsolved["status"], unsolved["points"]), ("unsolved", 3))

    def test_unfinished_or_impossible_holes_are_rejected_without_saving(self):
        self.sign_in(self.new_subject())

        for guesses, answer in (
            (["about"], "apple"),                      # not finished
            (["apple", "about"], "apple"),             # guessing after solving
            (["zzzzz", "apple"], "apple"),             # not a word
            (["apple"], "zzzzz"),                      # not a real answer
            (MISSES + ["apple"], "apple"),             # more than six guesses
        ):
            self.assertEqual(self.save(guesses, answer=answer).status_code, 422, guesses)

        self.assertEqual(self.client.get("/profile").json()["practice_stats"]["holes_played"], 0)

    def test_a_retried_save_returns_the_first_game_instead_of_saving_twice(self):
        self.sign_in(self.new_subject())
        ref = uuid4()

        first = self.save(["apple"], client_ref=ref)
        retry = self.save(["about", "apple"], client_ref=ref)

        self.assertEqual((first.status_code, retry.status_code), (201, 200))
        self.assertEqual(retry.json()["game"]["id"], first.json()["game"]["id"])
        self.assertEqual(len(retry.json()["game"]["guesses"]), 1)
        self.assertEqual(self.client.get("/profile").json()["practice_stats"]["holes_played"], 1)

    def test_concurrent_saves_of_one_hole_are_stored_once(self):
        self.sign_in(self.new_subject())
        ref = uuid4()
        cookies = self.client.cookies

        def submit():
            with TestClient(app, follow_redirects=False) as browser:
                browser.cookies = copy.copy(cookies)
                return self.save(["apple"], client_ref=ref, client=browser).status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = sorted(pool.map(lambda _: submit(), range(4)))

        self.assertEqual(statuses, [200, 200, 200, 201])
        self.assertEqual(self.client.get("/profile").json()["practice_stats"]["holes_played"], 1)

    def test_profile_keeps_practice_apart_from_solo(self):
        self.sign_in(self.new_subject())
        with patch("games.choose_answer", return_value="crane"):
            solo = self.client.post("/games", headers=ORIGIN).json()["game"]
        self.client.post(f"/games/{solo['id']}/guesses", json={"word": "crane", "guess_number": 1}, headers=ORIGIN)
        practice = self.save(["paper", "apple"]).json()["game"]

        profile = self.client.get("/profile").json()

        self.assertEqual((profile["stats"]["holes_played"], profile["stats"]["total_points"]), (1, -3))
        self.assertEqual((profile["practice_stats"]["holes_played"], profile["practice_stats"]["total_points"]), (1, -2))
        self.assertEqual({hole["mode"] for hole in profile["recent_holes"]}, {"solo", "practice"})
        # A Practice game is never playable or readable through the Solo endpoints.
        self.assertEqual(self.client.get(f"/games/{practice['id']}").status_code, 404)
        self.assertIsNone(self.client.get("/games/current").json()["game"])

    def test_players_cannot_reuse_or_see_each_others_practice(self):
        owner = self.new_player_client("Owner")
        other = self.new_player_client("Other")
        ref = uuid4()

        mine = self.save(["apple"], client_ref=ref, client=owner).json()["game"]
        theirs = self.save(["about", "apple"], client_ref=ref, client=other)

        self.assertEqual(theirs.status_code, 201)
        self.assertNotEqual(theirs.json()["game"]["id"], mine["id"])
        self.assertEqual(other.get("/profile").json()["practice_stats"]["total_points"], -2)


if __name__ == "__main__":
    unittest.main()
