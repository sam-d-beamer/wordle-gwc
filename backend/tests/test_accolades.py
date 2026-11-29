import unittest
from datetime import datetime

from player_profile import accolades
from support import APP_ORIGIN, AccountTestCase, player_id_of, seed_game

ORIGIN = {"Origin": APP_ORIGIN}


class AccoladeTests(AccountTestCase):
    def test_profile_shows_personal_fastest_solves_and_who_holds_the_record(self):
        ada = self.new_player_client("Ada")
        bob = self.new_player_client("Bob")
        ada_id, bob_id = player_id_of(ada), player_id_of(bob)
        seed_game(ada_id, 3, duration_ms=9000)                  # birdie
        seed_game(ada_id, 3, duration_ms=5000)                  # faster birdie
        seed_game(ada_id, 2, mode="solo", duration_ms=7000)     # eagle from an earlier Solo hole
        seed_game(ada_id, 5, duration_ms=1000)                  # bogey: no accolade
        seed_game(bob_id, 3, duration_ms=0)                     # the fastest birdie anyone has
        ada.post("/games/practice", json={"client_ref": "c0ffee00-0000-0000-0000-0000000000aa", "answer": "apple",
                                          "guesses": ["apple"], "duration_ms": 1}, headers=ORIGIN)  # Practice: ignored

        mine = {item["key"]: item for item in ada.get("/profile").json()["accolades"]}
        theirs = {item["key"]: item for item in bob.get("/profile").json()["accolades"]}

        self.assertEqual(set(mine), {"fastest_eagle", "fastest_birdie"})
        self.assertEqual((mine["fastest_birdie"]["duration_ms"], mine["fastest_birdie"]["record"]), (5000, False))
        self.assertEqual((mine["fastest_birdie"]["answer"], mine["fastest_birdie"]["mode"]), ("crane", "daily"))
        self.assertEqual(mine["fastest_eagle"]["mode"], "solo")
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
