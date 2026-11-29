import unittest
from datetime import datetime
from unittest.mock import patch

from database import get_connection
from player_profile import accolades
from support import APP_ORIGIN, AccountTestCase

ORIGIN = {"Origin": APP_ORIGIN}


class AccoladeTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        answer = patch("games.choose_answer", return_value="crane")
        answer.start()
        self.addCleanup(answer.stop)

    def solo(self, client, words, duration_ms):
        game = client.post("/games", headers=ORIGIN).json()["game"]
        for number, word in enumerate(words, start=1):
            client.post(f"/games/{game['id']}/guesses", json={"word": word, "guess_number": number}, headers=ORIGIN)
        with get_connection() as connection, connection.cursor() as cursor:
            cursor.execute("UPDATE dbo.games SET duration_ms = ? WHERE id = ?", (duration_ms, game["id"]))

    def test_profile_shows_personal_fastest_solves_and_who_holds_the_record(self):
        ada = self.new_player_client("Ada")
        bob = self.new_player_client("Bob")
        self.solo(ada, ["about", "above", "crane"], 9000)      # birdie
        self.solo(ada, ["about", "above", "crane"], 5000)      # faster birdie
        self.solo(ada, ["about", "crane"], 7000)               # eagle
        self.solo(ada, ["about", "above", "actor", "adapt", "crane"], 1000)  # bogey: no accolade
        self.solo(bob, ["about", "above", "crane"], 0)         # the fastest birdie anyone has
        ada.post("/games/practice", json={"client_ref": "c0ffee00-0000-0000-0000-0000000000aa", "answer": "apple",
                                          "guesses": ["apple"], "duration_ms": 1}, headers=ORIGIN)  # Practice: ignored

        mine = {item["key"]: item for item in ada.get("/profile").json()["accolades"]}
        theirs = {item["key"]: item for item in bob.get("/profile").json()["accolades"]}

        self.assertEqual(set(mine), {"fastest_eagle", "fastest_birdie"})
        self.assertEqual((mine["fastest_birdie"]["duration_ms"], mine["fastest_birdie"]["record"]), (5000, False))
        self.assertEqual((mine["fastest_birdie"]["answer"], mine["fastest_birdie"]["mode"]), ("crane", "solo"))
        self.assertEqual((theirs["fastest_birdie"]["duration_ms"], theirs["fastest_birdie"]["record"]), (0, True))
        self.assertEqual(self.new_player_client("Cat").get("/profile").json()["accolades"], [])


class AccoladeRulesTests(unittest.TestCase):
    def test_accolades_follow_score_order_and_ties_share_the_record(self):
        when = datetime(2026, 11, 29, 1, 2, 3)
        personal = {3: (4000, "crane", "daily", when), 1: (900, "slate", "solo", when)}

        result = accolades(personal, {1: 900, 3: 3000})

        self.assertEqual([item["key"] for item in result], ["fastest_hole_in_one", "fastest_birdie"])
        self.assertEqual([item["record"] for item in result], [True, False])
        self.assertEqual(result[0]["achieved_at"], "2026-11-29T01:02:03Z")


if __name__ == "__main__":
    unittest.main()
